import type {
  ClassQuestion,
  ClassQuestionSource,
  ClassQuestionType,
  ExtractClassQuestionsRequest,
  QuestionConfidence,
  QuestionOption,
  TranscriptSegment,
  TranscribeResult,
} from '../types'
import { formatHms } from '../utils/format'

/**
 * 课堂题目自动整理（第一阶段实现）。
 *
 * 输入只有原始转录，输出结构化题目：
 *   · 识别依据必须是老师原话，不能引用笔记摘要或 AI 自己生成的练习；
 *   · answer / solution 只在课堂明确给出时非空，绝不把推测当答案；
 *   · 识别不到题目就返回空数组，阅读器因此完全不渲染该模块。
 *
 * 第二阶段接真实 LLM 时，本文件的规则引擎退化为「兜底 + 校验」：
 * services/httpAiService.ts 会把同一份转录交给模型，
 * 再用这里的 normalizeClassQuestions() 校验返回 JSON 是否合法。
 */

/* ------------------------------------------------------------------ */
/* 1. 转录 → 句子单元                                                   */
/* ------------------------------------------------------------------ */

interface Unit {
  /** 全局序号，用于题目与讲解的先后关系判定 */
  i: number
  /** 该句在录音中的起始秒数（片段内按字数线性插值） */
  start: number
  speaker: string
  text: string
}

const TEACHER = /^(教师|老师|讲师|主讲)/
/** 真实 ASR 的机器标签：Paraformer 说话人分离只给 speaker_0 / speaker_1 */
const GENERIC_SPEAKER = /^(speaker|说话人|spk)[_\-\s]?\d+$/i
/** 句末标点，用于判断一句话是否说完 */
const SENTENCE_END = /[。！？]$/
/** 切句只按 。！？ 分，「；」经常出现在题干中间，切开就把题截坏了；省略号是老师念不下去的信号，要断开 */
const SENTENCE_SPLIT = /(?<=[。！？!?])|(?<=…)(?!…)/

function collapse(text: string): string {
  return text.replace(/\s+/g, ' ').trim()
}

function toUnits(segments: TranscriptSegment[]): Unit[] {
  const units: Unit[] = []
  let i = 0
  for (const seg of segments) {
    const sentences = seg.text.split(SENTENCE_SPLIT).filter((s) => s.trim().length > 0)
    if (!sentences.length) continue
    const span = Math.max(0, seg.end - seg.start)
    const totalChars = sentences.reduce((n, s) => n + s.length, 0) || 1
    let offset = 0
    for (const s of sentences) {
      const ratio = offset / totalChars
      units.push({
        i: i++,
        start: Math.round(seg.start + span * ratio),
        speaker: seg.speaker,
        text: s.trim(),
      })
      offset += s.length
    }
  }
  return units
}

/**
 * 判定哪些说话人是主讲人。
 * 转录带「教师 / 老师 / 讲师 / 主讲」标签时按标签判定；
 * 真实 ASR 只给 speaker_0 / speaker_1 时，把发言量最大的说话人当成主讲人——
 * 课堂录音里主讲人必然占绝大部分内容，没有这层回退的话整段真实转写会被过滤光。
 */
function buildTeacherGate(segments: TranscriptSegment[]): (speaker: string) => boolean {
  const labeled = new Set<string>()
  const volume = new Map<string, number>()
  for (const seg of segments) {
    const name = (seg.speaker ?? '').trim()
    if (!name) continue
    if (TEACHER.test(name)) labeled.add(name)
    volume.set(name, (volume.get(name) ?? 0) + seg.text.length)
  }
  if (labeled.size) return (speaker) => labeled.has(speaker.trim())

  let dominant = ''
  for (const [name, chars] of volume) {
    if (!GENERIC_SPEAKER.test(name)) continue
    if (!dominant || chars > (volume.get(dominant) ?? 0)) dominant = name
  }
  if (dominant) return (speaker) => speaker.trim() === dominant
  return () => false
}

/* ------------------------------------------------------------------ */
/* 2. 题目信号识别                                                      */
/* ------------------------------------------------------------------ */

/**
 * 出题信号规则：对「去掉口头起手词后的句子开头」做锚定匹配，
 * 命中第一条即认定是一道题。锚定（而不是全文搜索）是为了避免
 * 「这个问题我们再看一遍」这种指代被当成新题。
 */
const RULES: Array<{
  re: RegExp
  source: ClassQuestionSource
  weight: number
  /** 去掉「填空题，」这类题型标签 */
  strip?: boolean
}> = [
  // 课堂练习：…… / 课堂练习，把……做一下
  { re: /^(课堂练习|随堂练习|课内练习|练习题)[是为，、：:]?/, source: '课堂练习', weight: 4 },
  // 课后作业是习题二第 5 题
  { re: /^(课后作业|课后练习|作业)[是为，、：:]/, source: '课后作业', weight: 4 },
  // 例题一，…… / 习题 3：…… / 例2，……
  {
    re: /^(例题|习题|课后题|例)\s*[0-9一二三四五六七八九十]*\s*[，、：:]/,
    source: '课堂例题',
    weight: 4,
  },
  // 填空题，…… / 证明题，求证……
  {
    re: /^(选择题|填空题|计算题|证明题|简答题|判断题|问答题|应用题)[，、：:]/,
    source: '课堂例题',
    weight: 4,
    strip: true,
  },
  // 第二道计算题，…… / 第三问，……
  { re: /^第\s*[0-9一二三四五六七八九十]+\s*(道题|题|小题|问|道)[^。？]{0,10}[，、：:]/, source: '课堂例题', weight: 4 },
  // 看黑板上这道题：…… / PPT 上第 2 题：……
  { re: /^(PPT|ppt|黑板|板书|课件|投影|屏幕|讲义|材料)(上|里|中)?[^。？]{0,14}[：:]/, source: '课堂例题', weight: 3 },
  // 这道题我们来看：设 f(x) = ……
  { re: /^(这道|那道|本题|题目|题干|下面这道)[^。？]{0,18}[：:]/, source: '课堂例题', weight: 3 },
  // 我们看一道经典的题目，给定…… / 来看一道课堂练习题，计算……
  {
    re: /^[^。？]{0,12}(一道|1道|两道|几道)[^。？]{0,18}(题目|例题|习题|练习题|问题|题)[^。？]{0,10}[，、：:]/,
    source: '课堂例题',
    weight: 3,
  },
  // 看第 3 题：已知曲线……
  { re: /^第?\s*[0-9一二三四五六七八九十]+\s*(题|道题)[^。？]{0,10}[：:]/, source: '课堂例题', weight: 3 },
  // 谁来试试 / 哪位同学来答 / 大家思考一下（口头提问常在句中）
  {
    re: /^[^。？；]{0,10}(谁来|谁愿意|谁能|哪位同学|请问|请一位|大家思考|思考一下|考虑一下|想一想|想一下)/,
    source: '课堂提问',
    weight: 3,
  },
  // 先看一道问题：……
  { re: /^先看一道问题[：:]/, source: '课堂提问', weight: 3 },
]

/** 解题动作：题干里有没有真正的「求什么」 */
const TASK_VERB =
  /(求|计算|证明|求证|化简|解方程|解不等式|判断|选择|填空|代入|求导|积分|微分|最值|取值范围|写出|列出|画出|分析|是多少|等于多少|为什么)/

/** 引导性 / 反问性口语，绝不能当成正式习题 */
const GUIDING =
  /(听懂了吗|明白吗|清楚吗|我说清楚了吗|对不对|是吧|是不是就|有没有(问题|疑问|不懂)|有什么问题(吗|没)|还记得吗|有没有印象|大家说是不是|这样(写|算|讲)(可以|行)吗|需要我(再)?重复|能不能听到|听到了吗|跟上(了)?没|这样理解)/

/** 重复讲解同一道题的指代 */
const REPEAT_REF =
  /(刚才|前面|上面|之前)(那|这)\s*(道|个)?\s*题|再(讲|说|过|做|算|推)一(遍|下)|重新(做|算|讲)一(遍|下)|这道题我们(再|又)(讲|看|算)|这(个|道)(证明|推导|计算|做法)/

/** 转录不完整信号：题干被截断、条件没念完、题目只在画面上 */
const BROKEN =
  /(没念完|没写完|没说完|说不全|条件.{0,6}(忘|记|没念|没写|断|到)|看不太清|听不太清|录音.{0,6}断|中间(断了|断|跳|略)|这里(略|跳过|跳)|回头再?.{0,3}(看|补|说)|等下再补|稍后再补|题目在\s*(PPT|黑板|课件|幻灯片)上|条件是|……|…$)/

/**
 * 这些开头属于「讲解 / 答案 / 回指上一道题」，只在第二遍里做归属，
 * 不新建题目（以问号结尾的口头提问除外，那本来就是老师在现场发问）。
 */
const NOT_A_QUESTION = [
  /^(这道|那道|本题|该题|上面那道|刚才那道|前面那道|之前那道)(道题|小题|题|条件|问|个)/,
  /^(答案|参考答案|标准答案|正确选项|结果是|结果为|最后结果|应该选)/,
  /^(解|解答|证明|推导)[：:]/,
  /^第\s*[0-9一二三四五六七八九十]+\s*(道题|题|问)\s*的?\s*(答案|结果|思路)/,
]

/** 口头起手词：判断句子真正的主干之前先剥掉 */
const LEAD_COMMA =
  /^(好|嗯+|哦|对|那|那么|其实|当然|反正|记住|注意|所以|因此|然后|接着|继续|也就是说)[，,、：:]\s*/
const LEAD_FREE =
  /^(那\s*)?(我们|大家|同学们|下面|接下来|现在|一起|来|最后|先看|来看|接着看|继续看|再来看|看|讲|来讲|考虑|请)[，,、]?\s*/

function core(text: string): string {
  let t = collapse(text)
  for (let i = 0; i < 6; i++) {
    const next = t.replace(LEAD_COMMA, '').replace(LEAD_FREE, '').replace(/^[\s，、：:]+/, '')
    if (next === t) break
    t = next
  }
  return t
}

/** 该句是否构成一道题；命中返回识别依据 */
function detectQuestion(text: string): { source: ClassQuestionSource; weight: number; strip: boolean } | null {
  const t = core(text)
  if (!t || GUIDING.test(t)) return null
  if (NOT_A_QUESTION.some((re) => re.test(t)) && !/[？?]$/.test(t)) return null
  for (const rule of RULES) {
    if (rule.re.test(t)) return { source: rule.source, weight: rule.weight, strip: !!rule.strip }
  }
  // 兜底：句子以问号收尾，且带题目关键词（「为什么钻石比水贵？」这类随口感叹不算题）
  if (/[？?]$/.test(t) && /(题目|例题|习题|小问|问题|多少|填空|选择|计算|证明|求解|哪[一-龥]?个)/.test(t)) {
    return { source: '课堂提问', weight: 2, strip: false }
  }
  return null
}

/** 句子主干：去掉「好，」「我们」这类口水词，保留题号 */
function contentOf(text: string, stripLabel: boolean): string {
  let t = collapse(text)
    .replace(LEAD_COMMA, '')
    .replace(/^(我们|大家|同学们|下面|接下来|现在)[，,、]?\s*/, '')
    .replace(/^(先看|来看|看|请|来)[，,、]?\s*/, '')
  if (stripLabel) t = t.replace(/^[^，、：:]{1,6}[，、：:]\s*/, '')
  // 「看黑板上这道题：……」「PPT 上第 2 题：……」——指示语去掉，题干原样保留
  t = t.replace(/^(看?|请看)?\s*(PPT|ppt|黑板|板书|课件|投影|屏幕|讲义|材料)(上|里|中)?(这道|那|第[0-9一二三四五六七八九十]+)?\s*(题|小题|例子)\s*[，、：:]\s*/, '')
  return t.trim()
}

/* ------------------------------------------------------------------ */
/* 3. 题型 / 选项 / 答案 / 讲解                                          */
/* ------------------------------------------------------------------ */

function classify(text: string, options: QuestionOption[]): ClassQuestionType {
  if (options.length >= 2) return '选择题'
  if (/(填空|空格|横线|括号里|(（|\()\s*(）|\)))/.test(text)) return '填空题'
  if (/(证明|求证|推证|验证.{0,8}成立|说明.{0,8}成立)/.test(text)) return '证明题'
  if (/(计算|求|化简|积分|求导|微分|解方程|解不等式|代入|等于多少|最值|取值范围|极限)/.test(text))
    return '计算题'
  if (/(为什么|简述|说明|比较|分析|列举|什么是|谈谈|解释|概括)/.test(text)) return '简答题'
  return '其他'
}

const OPTION_MARK =
  /(?:选项\s*)?([A-D])\s*(?:选项\s*)?(?:[．.、）)：:]|[是为]|还有|也有|等于)/g
/** 一句话是不是以「A．… / A 选项是… / 选项 C 还有…」开头（选项被单独念出来） */
const OPTION_START =
  /^(?:选项\s*)?[A-D](?:\s*选项)?\s*(?:[．.、）)：:]|[是为]|还有|也有|等于)/
/** 选项里混进来的讲解尾巴 */
const OPTION_CUT =
  /[。！？；]|\s*[，,]\s*(?:别|注意|这里|这里要|因为|所以|也就是|千万|漏掉|不要|这样|容易错)/

/** 从题目所在句子（含紧随其后的选项句）里抽选项，凑不齐两个就当作没有选项 */
function extractOptions(units: Unit[], from: number, isTeacher: (speaker: string) => boolean): QuestionOption[] {
  const window: string[] = [units[from].text]
  for (let i = from + 1; i <= from + 4 && i < units.length; i += 1) {
    const u = units[i]
    if (!isTeacher(u.speaker) || !OPTION_START.test(core(u.text))) break
    window.push(u.text)
  }
  const joined = window.map((t) => collapse(t)).join(' ')
  const marks = [...joined.matchAll(OPTION_MARK)]
  if (marks.length < 2) return []
  const out: QuestionOption[] = []
  for (let i = 0; i < marks.length; i += 1) {
    const mark = marks[i]
    const key = mark[1]
    if (out.some((o) => o.key === key)) continue
    const from = (mark.index ?? 0) + mark[0].length
    const to = i + 1 < marks.length ? (marks[i + 1].index ?? joined.length) : joined.length
    const text = joined
      .slice(from, to)
      .split(OPTION_CUT)[0]
      .replace(/^[：:，,、\s]+/, '')
      .trim()
    if (text) out.push({ key, text: text.slice(0, 60) })
  }
  if (out.length < 2) return []
  // 必须是从 A 开始的连续字母，否则是「所以 B 是左孩子」这种叙述
  const first = out[0].key.charCodeAt(0)
  if (first !== 65) return []
  for (let i = 1; i < out.length; i += 1) {
    if (out[i].key.charCodeAt(0) !== out[i - 1].key.charCodeAt(0) + 1) return []
  }
  return out.slice(0, 6)
}

/**
 * 课堂明确给出答案的说法。按优先级匹配，命中就取后面的结论片段，
 * 绝不由模型/规则自行补全：找不到这些字样时 answer 保持 null。
 */
const ANSWER_PATTERNS: RegExp[] = [
  /(?:正确|参考|标准)?答案\s*(?:给出来|给出|就是|是|为|给)\s*[：:，、]?\s*(.+)/,
  /答案[^。？]{0,8}?(?:填|选)\s*[：:，、]?\s*(.+)/,
  /(?:最后)?结果\s*(?:就是|等于|为|是)\s*[：:，、]?\s*(.+)/,
  /(?:所以|因此)\s*(?:这道题|这题|应该|应)?\s*(?:选|是|等于|得|到)\s*[：:，、]?\s*(.+)/,
  /(?:^|(?<=[，。；、\s]))(?:应该|正确)?[选填]\s*([A-D](?:\s*[，、]\s*[A-D])*)\s*(?:[。！.？?]|$)/,
]

/** 答案后面的讲解尾巴，不属于结论本身 */
const ANSWER_CUT =
  /[，,、]\s*(也就是|也就是说|即|所以|因此|因为|由于|说明|这意味着|方向|属于|时间标志|标志是|这一步|这里|别|注意|千万|漏掉|不要|这样)/

function extractAnswer(text: string): string | null {
  const t = collapse(text)
  for (const re of ANSWER_PATTERNS) {
    const m = re.exec(t)
    if (!m) continue
    let seg = m[1].split(ANSWER_CUT)[0].replace(/[。！？；，、\s]+$/, '').trim()
    seg = seg.replace(/^(就是|等于|为|是|给|了)\s*[：:，、]?\s*/, '').trim()
    if (seg.length < 1 || seg.length > 80) continue
    if (/^(什么|多少|怎样|为什么|哪|它|这个|那个)$/.test(seg)) continue
    // 「答案是 140 牛」里的正负号说明留在 answer 里即可，不再拼整句讲解
    return seg
  }
  return null
}

/** 老师在现场讲过的解题步骤（不含答案也算），必须出现明显的步骤表述 */
const SOLUTION_RE =
  /(解[:：]|解答[:：]|证明[:：]|推导[:：]|解得|第一步|第二步|先(用|对|由|代|设|取|求|算|化|配方|因式分解|代入|规定|画|列)|再(代|化|求|乘|取|看|算|配方|因式分解|积分|考虑)|由.{1,16}得|代入|求导得|化简得|积分得|得到结论|我们可以|关键(是|在)|思路(是|很清晰)|规定正方向|用(动量定理|牛顿第[一二三]定律|分部积分|洛必达|链式法则|求导法则|等比数列|勾股|能量守恒|动态规划|贪心|二分|哈希|点斜式)|套(公式|一下)|按(公式|动量|牛顿|定义))/

const SOLUTION_HEAD = /^(解|解答|证明|推导)[：:]/

function extractSolution(text: string): string | null {
  const t = collapse(text)
  if (!SOLUTION_RE.test(t)) return null
  const seg = t.replace(SOLUTION_HEAD, '').trim()
  if (seg.length < 6) return null
  return seg.length > 300 ? `${seg.slice(0, 300)}…` : seg
}

/* ------------------------------------------------------------------ */
/* 4. 去重合并                                                          */
/* ------------------------------------------------------------------ */

function fingerprint(text: string): string {
  return text
    .replace(/[，,。、；;：:！!？?\s（）()【】""''"'·…\-—]/g, '')
    .replace(/^(老师|我们|大家|那|这|注意|请看|现在)+/, '')
}

function bigrams(text: string): Set<string> {
  const set = new Set<string>()
  for (let i = 0; i < text.length - 1; i += 1) set.add(text.slice(i, i + 2))
  if (!set.size && text.length) set.add(text)
  return set
}

/** 同一道题的判定：完全一致、包含关系，或字符二元组相似度 ≥ 0.7 */
function isSameQuestion(a: string, b: string): boolean {
  const fa = fingerprint(a)
  const fb = fingerprint(b)
  if (!fa || !fb) return false
  if (fa === fb) return true
  if (fa.length >= 10 && fb.length >= 10 && (fa.includes(fb) || fb.includes(fa))) return true
  const ga = bigrams(fa)
  const gb = bigrams(fb)
  let inter = 0
  for (const g of ga) if (gb.has(g)) inter += 1
  const union = ga.size + gb.size - inter
  return union > 0 && inter / union >= 0.7
}

/* ------------------------------------------------------------------ */
/* 5. 主流程                                                            */
/* ------------------------------------------------------------------ */

interface Draft {
  start: number
  speaker: string
  source: ClassQuestionSource
  weight: number
  content: string
  evidence: string
  options: QuestionOption[]
  answer: string | null
  solution: string | null
  truncated: boolean
  broken: boolean
  repeats: number[]
  unitIndex: number
}

function buildDraft(unit: Unit, hit: { source: ClassQuestionSource; weight: number; strip: boolean }): Draft {
  const content = contentOf(unit.text, hit.strip)
  return {
    start: unit.start,
    speaker: unit.speaker,
    source: hit.source,
    weight: hit.weight,
    content,
    evidence: unit.text,
    options: [],
    answer: null,
    solution: null,
    truncated: !SENTENCE_END.test(content),
    broken: BROKEN.test(content),
    repeats: [],
    unitIndex: unit.i,
  }
}

/** 老师把「求……」单独念成一句时，把它并回题干，避免出现只有条件没有问题的一半题目 */
const STEM_CONT = /^(求|计算|证明|求证|请|判断|写出|指出|分析|又|且|已知|其中|则|并且|而且|代|令)/

function appendStem(draft: Draft, units: Unit[], isTeacher: (speaker: string) => boolean): void {
  if (TASK_VERB.test(draft.content)) return
  for (let i = draft.unitIndex + 1; i <= draft.unitIndex + 2 && i < units.length; i += 1) {
    const u = units[i]
    if (!isTeacher(u.speaker)) break
    if (detectQuestion(u.text)) break
    const t = collapse(u.text)
    if (!STEM_CONT.test(t)) break
    if (ANSWER_PATTERNS.some((re) => re.test(t))) break
    draft.content = collapse(`${draft.content}${t}`)
    draft.evidence = collapse(`${draft.evidence} ${t}`)
    draft.truncated = !SENTENCE_END.test(draft.content)
    draft.unitIndex = i
  }
}

function confidenceOf(draft: Draft): QuestionConfidence {
  const len = fingerprint(draft.content).length
  if (draft.broken || len < 10) return 'low'
  if (draft.weight >= 3 && !draft.truncated && len >= 16) return 'high'
  if (draft.weight >= 2 && !draft.truncated) return 'medium'
  if (draft.weight >= 3) return 'medium'
  return 'low'
}

function reviewReason(draft: Draft, confidence: QuestionConfidence): string | undefined {
  if (draft.broken) return '题目内容不完整，建议核对原始录音'
  if (draft.truncated) return '题目内容不完整，建议核对原始录音'
  if (fingerprint(draft.content).length < 10) return '题目内容不完整，建议核对原始录音'
  if (confidence === 'low') return '识别置信度较低，建议核对原始录音'
  return undefined
}

function finalize(draft: Draft, seq: number): ClassQuestion {
  const confidence = confidenceOf(draft)
  const reason = reviewReason(draft, confidence)
  const q: ClassQuestion = {
    question_id: `cq-${Math.round(draft.start)}-${seq}`,
    question_type: classify(`${draft.content} ${draft.options.map((o) => o.text).join(' ')}`, draft.options),
    question_source: draft.source,
    question_content: draft.content,
    options: draft.options,
    answer: draft.answer,
    solution: draft.solution,
    source_time: formatHms(draft.start),
    source_start: draft.start,
    confidence,
    needs_review: Boolean(reason),
    evidence: draft.evidence,
  }
  if (draft.repeats.length) {
    q.repeated_at = Array.from(new Set(draft.repeats.map((s) => formatHms(s))))
  }
  if (reason) q.review_reason = reason
  return q
}

/** 讲解、答案最多回看多少句去找对应的那道题 */
const ATTRIB_LOOKBACK = 12

/**
 * 从转录原文识别课堂题目。
 * 纯函数、无随机：同样的转录必然得到同样的结果，可直接用于单元测试。
 * 识别不到任何题目时返回空数组，阅读器因此不会渲染题目模块。
 */
export function extractQuestionsFromTranscript(transcript: TranscribeResult): ClassQuestion[] {
  const segments = transcript.segments ?? []
  const units = toUnits(segments)
  if (!units.length) return []

  const isTeacher = buildTeacherGate(segments)
  const drafts: Draft[] = []

  /** 找这道句子上最近的一道题（讲解与答案总是跟在题目后面） */
  const lastDraftBefore = (index: number): number => {
    for (let i = drafts.length - 1; i >= 0; i -= 1) {
      const gap = index - drafts[i].unitIndex
      if (gap > 0 && gap <= ATTRIB_LOOKBACK) return i
    }
    return -1
  }

  // 第一遍：从老师的话里找题
  for (const unit of units) {
    if (!isTeacher(unit.speaker)) continue

    // 「刚才那道题再讲一遍」→ 合并到已有题目，不新增（这类句子本身不含出题信号）
    if (drafts.length && REPEAT_REF.test(core(unit.text))) {
      drafts[drafts.length - 1].repeats.push(unit.start)
      continue
    }

    const hit = detectQuestion(unit.text)
    if (!hit) continue

    const content = contentOf(unit.text, hit.strip)
    const dup = drafts.findIndex((d) => isSameQuestion(d.content, content))
    if (dup >= 0) {
      const kept = drafts[dup]
      kept.repeats.push(unit.start)
      if (content.length > kept.content.length) {
        kept.content = content
        kept.evidence = unit.text
        kept.truncated = !SENTENCE_END.test(content)
      }
      kept.weight = Math.max(kept.weight, hit.weight)
      continue
    }

    const draft = buildDraft(unit, hit)
    draft.options = extractOptions(units, unit.i, isTeacher)
    drafts.push(draft)
    appendStem(draft, units, isTeacher)
  }

  if (!drafts.length) return []

  // 第二遍：把课堂上明确给出的答案与讲解过程归到对应的题目上
  for (const unit of units) {
    if (!isTeacher(unit.speaker)) continue
    if (detectQuestion(unit.text)) continue
    const t = core(unit.text)
    if (REPEAT_REF.test(t)) continue
    const at = lastDraftBefore(unit.i)
    if (at < 0) continue
    const draft = drafts[at]
    // 「解：……」这类整段是讲解过程，不能当成答案
    if (!SOLUTION_HEAD.test(t)) {
      const answer = extractAnswer(unit.text)
      if (answer && !draft.answer) draft.answer = answer
    }
    const solution = extractSolution(unit.text)
    if (solution && !draft.solution) draft.solution = solution
  }

  return drafts
    .sort((a, b) => a.start - b.start)
    .map((d, i) => finalize(d, i + 1))
}

/* ------------------------------------------------------------------ */
/* 6. 真实 API 返回值的校验（防止模型瞎编字段）                          */
/* ------------------------------------------------------------------ */

const TYPES: ClassQuestionType[] = ['选择题', '填空题', '计算题', '证明题', '简答题', '其他']
const SOURCES: ClassQuestionSource[] = ['课堂例题', '课堂练习', '课后作业', '课堂提问']
const LEVELS: QuestionConfidence[] = ['high', 'medium', 'low']

function str(v: unknown): string | null {
  if (typeof v !== 'string') return null
  const t = v.trim()
  return t ? t : null
}

/**
 * 校验 / 归一化后端返回的题目 JSON。
 * 任何一条缺少题干或时间戳都会被丢弃：宁可少题，也不展示无依据的题目。
 */
export function normalizeClassQuestions(raw: unknown): ClassQuestion[] {
  if (!Array.isArray(raw)) return []
  const out: ClassQuestion[] = []
  raw.forEach((item, i) => {
    if (!item || typeof item !== 'object') return
    const o = item as Record<string, unknown>
    const content = str(o.question_content)
    if (!content) return
    const startSec =
      typeof o.source_start === 'number' && Number.isFinite(o.source_start) ? o.source_start : 0
    const time = str(o.source_time) ?? formatHms(startSec)
    const options = Array.isArray(o.options)
      ? o.options
          .map((x) => {
            if (!x || typeof x !== 'object') return null
            const opt = x as Record<string, unknown>
            const key = str(opt.key)
            const text = str(opt.text)
            return key && text ? { key, text } : null
          })
          .filter((x): x is QuestionOption => Boolean(x))
      : []
    const confidence = LEVELS.includes(o.confidence as QuestionConfidence)
      ? (o.confidence as QuestionConfidence)
      : 'low'
    const q: ClassQuestion = {
      question_id: str(o.question_id) ?? `cq-api-${i + 1}`,
      question_type: TYPES.includes(o.question_type as ClassQuestionType)
        ? (o.question_type as ClassQuestionType)
        : options.length >= 2
          ? '选择题'
          : '其他',
      question_source: SOURCES.includes(o.question_source as ClassQuestionSource)
        ? (o.question_source as ClassQuestionSource)
        : '课堂提问',
      question_content: content,
      options,
      answer: str(o.answer),
      solution: str(o.solution),
      source_time: time,
      source_start: startSec,
      confidence,
      needs_review: o.needs_review === true || confidence === 'low',
      evidence: str(o.evidence) ?? content,
    }
    const reason = str(o.review_reason)
    if (q.needs_review) q.review_reason = reason ?? '识别结果需要核对，建议回听原始录音'
    if (Array.isArray(o.repeated_at)) {
      const list = o.repeated_at.filter((x): x is string => typeof x === 'string')
      if (list.length) q.repeated_at = list
    }
    out.push(q)
  })
  return out
}

/** 供真实 API 使用的提示词（第二阶段直接发给模型） */
export function classQuestionPrompt(req: ExtractClassQuestionsRequest): string {
  return [
    '你是课堂题目整理器。只依据下面的课堂转录原文，提取老师在课上讲解、展示或布置的题目。',
    '',
    '规则：',
    '1. 只提取正式题目：课堂例题、PPT 或板书上被念出来的题、老师口头提出并要求回答的问题、课堂练习、课后作业。',
    '2. 不要把「听懂了吗」「对不对」这类教学引导性反问当成题目。',
    '3. 答案与解题过程只有老师在课上明确给出时才填写，否则填 null。严禁推测、补全或使用你自己的知识。',
    '4. 题干不完整时保留可识别部分，设 needs_review=true 并给出 review_reason，不得自行补全条件。',
    '5. 同一道题重复讲解时合并为一条，保留最早时间戳，其余时间写入 repeated_at。',
    '6. 按题目在录音中出现的顺序输出；没有题目返回空数组 []。',
    '7. 每条必须带 evidence（转录原文句子）与 source_time（HH:MM:SS）。',
    '',
    '输出合法 JSON 数组，字段：question_id, question_type(选择题|填空题|计算题|证明题|简答题|其他),',
    'question_source(课堂例题|课堂练习|课后作业|课堂提问), question_content, options[{key,text}],',
    'answer, solution, source_time, source_start, confidence(high|medium|low), needs_review, evidence, repeated_at。',
    '',
    `课程：${req.courseName ?? '未标注'}`,
    '转录原文：',
    JSON.stringify(req.transcript.segments),
  ].join('\n')
}
