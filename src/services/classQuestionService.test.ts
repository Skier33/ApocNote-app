import { describe, expect, it } from 'vitest'
import {
  extractQuestionsFromTranscript,
  normalizeClassQuestions,
} from './classQuestionService'
import { calculus, dataStructure, economics, english, physics } from '../data/transcripts'
import type { TranscribeResult } from '../types'

/** 造一份转录：每项 [起始秒, 结束秒, 说话人, 文本] */
function tr(segments: [number, number, string, string][], duration = 3600): TranscribeResult {
  const list = segments.map(([start, end, speaker, text]) => ({ start, end, speaker, text }))
  return { duration, segments: list, text: list.map((s) => s.text).join('') }
}

describe('场景 A：课堂中有老师讲解的计算题', () => {
  const qs = extractQuestionsFromTranscript(
    tr([
      [0, 30, '教师', '例题四，求 f(x) 等于 x 的立方减 3x 在闭区间 0 到 3 上的最小值。'],
      [30, 70, '教师', '解：先求导得 3 x 平方减 3，令它等于零，得 x 等于一，再比较端点值。'],
      [70, 92, '教师', '所以最小值是负二，答案是 -2。'],
    ]),
  )

  it('识别出题目并保留题干与时间戳', () => {
    expect(qs).toHaveLength(1)
    expect(qs[0].question_content).toContain('例题四')
    expect(qs[0].question_type).toBe('计算题')
    expect(qs[0].question_source).toBe('课堂例题')
    expect(qs[0].source_time).toBe('00:00:00')
    expect(qs[0].source_start).toBe(0)
  })

  it('课堂讲解过程与答案被关联回题目', () => {
    expect(qs[0].solution).toContain('先求导')
    expect(qs[0].answer).toBe('-2')
    expect(qs[0].confidence).toBe('high')
    expect(qs[0].needs_review).toBe(false)
  })

  it('evidence 必须是转录原文句子', () => {
    expect(qs[0].evidence).toContain('求 f(x) 等于 x 的立方减 3x')
  })
})

describe('场景 B：只有理论讲解，没有任何题目', () => {
  it('返回空数组，前端因此不渲染模块', () => {
    const qs = extractQuestionsFromTranscript(
      tr([
        [0, 34, '教师', '这一节讲边际效用递减，注意它描述的是连续消费同一商品时新增满足感下降。'],
        [34, 76, '教师', '总效用曲线向上凸，边际效用就是它在该点的斜率，斜率越来越小。'],
        [76, 110, '教师', '这个规律说明的是心理感受，不是商品本身的重要程度。'],
        [110, 140, '教师', '大家课后把这一节的概念再复习一遍。'],
      ]),
    )
    expect(qs).toEqual([])
  })

  it('教学引导性反问不算题', () => {
    const qs = extractQuestionsFromTranscript(
      tr([
        [0, 20, '教师', '这样理解对不对？大家听懂了吗？'],
        [20, 40, '教师', '有没有问题？没有问题我们继续。'],
      ]),
    )
    expect(qs).toEqual([])
  })

  it('学生提问不算老师布置的题目', () => {
    const qs = extractQuestionsFromTranscript(
      tr([
        [0, 20, '学生', '老师，那这道题能不能用洛必达法则求极限？'],
        [20, 40, '教师', '可以，但要先验证是未定式。'],
      ]),
    )
    expect(qs).toEqual([])
  })
})

describe('场景 C：老师提出问题但没有给出答案', () => {
  const qs = extractQuestionsFromTranscript(
    tr([
      [0, 26, '教师', '那大家想一想，火箭在真空中加速靠的是什么？这个问题我下节课开头提问。'],
      [26, 50, '教师', '先把思路写在笔记本上，我们继续看下一个知识点。'],
    ]),
  )

  it('保留问题，答案与讲解为 null', () => {
    expect(qs).toHaveLength(1)
    expect(qs[0].question_source).toBe('课堂提问')
    expect(qs[0].answer).toBeNull()
    expect(qs[0].solution).toBeNull()
  })

  it('课堂未提供答案时不编造', () => {
    // 题干里出现「火箭」是转录原文，关键是答案与讲解不能被 AI 补出来
    const filled = `${qs[0].answer ?? ''}${qs[0].solution ?? ''}`
    expect(filled).toBe('')
    expect(JSON.stringify({ answer: qs[0].answer, solution: qs[0].solution })).not.toMatch(/动量守恒|反冲|喷气/)
    expect(qs[0].question_content).toContain('靠的是什么')
  })
})

describe('场景 D：录音中题目被截断', () => {
  const qs = extractQuestionsFromTranscript(
    tr([
      [120, 160, '教师', '第二道计算题，求极限当 x 趋于零时 e 的 x 次方减一再减 x 除以 x 的平方，条件是……'],
      [160, 190, '教师', '条件我念到这儿，录音好像断了一下，回头我再补。'],
    ]),
  )

  it('保留可识别部分并标记 needs_review', () => {
    expect(qs).toHaveLength(1)
    expect(qs[0].needs_review).toBe(true)
    expect(qs[0].review_reason).toContain('建议核对原始录音')
    expect(qs[0].confidence).toBe('low')
    expect(qs[0].source_time).toBe('00:02:00')
  })

  it('不擅自补全缺失条件，也不给出答案', () => {
    expect(qs[0].question_content).toContain('e 的 x 次方')
    expect(qs[0].question_content.length).toBeLessThan(80)
    expect(qs[0].answer).toBeNull()
  })
})

describe('场景 E：同一道题被重复讲解', () => {
  const qs = extractQuestionsFromTranscript(
    tr([
      [0, 30, '教师', '例题五，计算定积分，从 0 到 1 的 x 乘以 e 的 x 次方 dx。'],
      [30, 70, '教师', '解：用分部积分，先取 u 等于 x，dv 等于 e 的 x 次方 dx，结果是 1。'],
      [70, 96, '教师', '刚才那道题我们再讲一遍，分部积分的关键是别把 u 选错。'],
      [96, 120, '教师', '例题五，计算定积分从 0 到 1 的 x 乘以 e 的 x 次方 dx，别漏了上下限。'],
    ]),
  )

  it('合并成一道题，不重复展示', () => {
    expect(qs).toHaveLength(1)
  })

  it('保留最早时间戳，重复时间点单独记录', () => {
    expect(qs[0].source_time).toBe('00:00:00')
    expect(qs[0].repeated_at).toEqual(['00:01:10', '00:01:36'])
  })

  it('重复讲解里的解题过程仍归属同一题', () => {
    expect(qs[0].solution).toContain('分部积分')
    expect(qs[0].answer).toBeNull()
  })
})

describe('题型、来源与排序规则', () => {
  it('选择题识别选项并记录选项答案', () => {
    const qs = extractQuestionsFromTranscript(
      tr([
        [0, 30, '教师', '选择题，看黑板上这道题：n 个结点的二叉链表空链域个数是多少？A．n 减 1 B．n C．n 加 1 D．2n。'],
        [30, 60, '教师', '总链域 2n，用掉 n 减 1，所以空链域是 n 加 1。选 C。'],
      ]),
    )
    expect(qs[0].question_type).toBe('选择题')
    expect(qs[0].options.map((o) => o.key)).toEqual(['A', 'B', 'C', 'D'])
    expect(qs[0].answer).toBe('C')
  })

  it('填空题按括号空位判定', () => {
    const qs = extractQuestionsFromTranscript(
      tr([[0, 30, '教师', '填空题，线索二叉树中 ltag 等于零表示左孩子指向（　　）。']] ),
    )
    expect(qs[0].question_type).toBe('填空题')
  })

  it('证明题单独归类', () => {
    const qs = extractQuestionsFromTranscript(
      tr([[0, 30, '教师', '证明题，求证内力不改变质点系的总动量。']] ),
    )
    expect(qs[0].question_type).toBe('证明题')
  })

  it('课后作业与课堂练习分别归类', () => {
    const qs = extractQuestionsFromTranscript(
      tr([
        [0, 20, '教师', '课堂练习，把习题二第 3 题做一下，求曲线在 x 等于二处的切线方程。'],
        [20, 40, '教师', '课后作业是习题二的第 5 题和第 7 题，下次上课前交。'],
      ]),
    )
    expect(qs.map((q) => q.question_source)).toEqual(['课堂练习', '课后作业'])
  })

  it('按课堂出现顺序排列', () => {
    const qs = extractQuestionsFromTranscript(
      tr([
        [0, 20, '教师', '例题一，求函数在零点处的导数。'],
        [60, 80, '教师', '例题二，计算下面这个极限的值。'],
        [120, 140, '教师', '例题三，证明这个级数收敛。'],
      ]),
    )
    expect(qs.map((q) => q.source_start)).toEqual([0, 60, 120])
    expect(qs.map((q) => q.question_content)).toEqual([
      '例题一，求函数在零点处的导数。',
      '例题二，计算下面这个极限的值。',
      '例题三，证明这个级数收敛。',
    ])
  })
})

describe('演示转录（应用内实际数据）', () => {
  it('数学课：例题、截断题、提问与作业都被识别', () => {
    const qs = extractQuestionsFromTranscript(calculus)
    expect(qs.length).toBeGreaterThanOrEqual(4)
    expect(qs.some((q) => q.question_source === '课堂练习')).toBe(true)
    expect(qs.some((q) => q.question_source === '课后作业')).toBe(true)
    expect(qs.some((q) => q.needs_review)).toBe(true)
    expect(qs.every((q) => q.evidence.length > 0)).toBe(true)
  })

  it('数学课：重复讲解的例题一合并成一道', () => {
    const qs = extractQuestionsFromTranscript(calculus)
    const first = qs.find((q) => q.question_content.includes('x 的平方乘以 sin'))
    expect(first?.repeated_at?.length).toBe(1)
    expect(first?.answer).toBe('0')
  })

  it('数据结构课：选择题与填空题都在', () => {
    const qs = extractQuestionsFromTranscript(dataStructure)
    expect(qs.some((q) => q.question_type === '选择题')).toBe(true)
    expect(qs.some((q) => q.question_type === '填空题')).toBe(true)
  })

  it('物理课：证明题被学生上台作答，没有课堂答案就留空', () => {
    const qs = extractQuestionsFromTranscript(physics)
    const proof = qs.find((q) => q.question_type === '证明题')
    expect(proof).toBeTruthy()
    expect(proof?.answer).toBeNull()
  })

  it('英语与经济学课：没有题目，返回空数组', () => {
    expect(extractQuestionsFromTranscript(english)).toEqual([])
    expect(extractQuestionsFromTranscript(economics)).toEqual([])
  })
})

describe('真实 ASR 说话人标签（Paraformer speaker_0 / speaker_1）', () => {
  it('没有「教师」标签时，发言量最大的说话人被视为主讲人', () => {
    const qs = extractQuestionsFromTranscript(
      tr([
        [0, 30, 'speaker_0', '例题一，求 f(x) 等于 x 的平方在 x 等于二处的导数。'],
        [30, 50, 'speaker_0', '解：先求导得 2x，代入二得到四。'],
        [50, 60, 'speaker_0', '所以答案是 4。'],
        [60, 70, 'speaker_1', '老师，为什么要求导？'],
      ]),
    )
    expect(qs).toHaveLength(1)
    expect(qs[0].question_content).toContain('例题一')
    expect(qs[0].answer).toBe('4')
    expect(qs[0].solution).toContain('先求导')
  })

  it('学生（speaker_1）的发言不会被当成课堂题目', () => {
    const qs = extractQuestionsFromTranscript(
      tr([
        [0, 20, 'speaker_0', '这一节讲向量空间的定义与八条运算律。'],
        [20, 50, 'speaker_0', '大家先把定义抄一遍，注意封闭性。'],
        [50, 70, 'speaker_1', '选择题，A 和 B 哪个才是对的？'],
      ]),
    )
    expect(qs).toEqual([])
  })

  it('选项仍只从主讲人的句子里抽取', () => {
    const qs = extractQuestionsFromTranscript(
      tr([
        [0, 30, 'speaker_0', '选择题，下列哪个是导数？A．1 B．2 C．3 D．4'],
        [30, 40, 'speaker_1', 'A．1'],
        [40, 50, 'speaker_0', '选 C。'],
      ]),
    )
    expect(qs).toHaveLength(1)
    expect(qs[0].options.map((o) => o.key)).toEqual(['A', 'B', 'C', 'D'])
    expect(qs[0].answer).toBe('C')
  })
})

describe('真实 API 返回值校验 normalizeClassQuestions', () => {
  it('合法 JSON 原样保留', () => {
    const out = normalizeClassQuestions([
      {
        question_id: 'q1',
        question_type: '计算题',
        question_source: '课堂例题',
        question_content: '求极限值。',
        options: [],
        answer: '1',
        solution: '先通分再代入。',
        source_time: '00:12:35',
        source_start: 755,
        confidence: 'high',
        needs_review: false,
        evidence: '例题三，求极限值。',
      },
    ])
    expect(out).toHaveLength(1)
    expect(out[0].source_start).toBe(755)
  })

  it('丢弃缺题干或非法条目，不展示无依据的题', () => {
    const out = normalizeClassQuestions([
      { question_content: '' },
      { question_content: '   ' },
      'not-an-object',
      null,
      { question_content: '有效题干', source_time: '00:01:00' },
    ])
    expect(out).toHaveLength(1)
    expect(out[0].question_content).toBe('有效题干')
  })

  it('越界枚举回退，低置信度强制 needs_review', () => {
    const out = normalizeClassQuestions([
      { question_content: '题干', question_type: '推断题', question_source: 'AI 自编', confidence: 'low' },
    ])
    expect(out[0].question_type).toBe('其他')
    expect(out[0].question_source).toBe('课堂提问')
    expect(out[0].needs_review).toBe(true)
    expect(out[0].review_reason).toBeTruthy()
  })

  it('模型给出的字符串答案不会被当成对象透传', () => {
    const out = normalizeClassQuestions([
      { question_content: '题干', answer: { text: 'B' }, solution: undefined, options: 'A．x' },
    ])
    expect(out[0].answer).toBeNull()
    expect(out[0].solution).toBeNull()
    expect(out[0].options).toEqual([])
  })

  it('非数组输入返回空数组', () => {
    expect(normalizeClassQuestions(null)).toEqual([])
    expect(normalizeClassQuestions({ questions: [] })).toEqual([])
  })
})
