import type { TranscribeResult } from '../types'

/**
 * 课堂转录样例（模拟 ASR 输出）。
 *
 * 这里只有「原始转写稿」，没有任何题目数据 —— 课堂例题与习题模块里的每一道题
 * 都是 services/classQuestionService 从这些文字里识别出来的，
 * 换成真实 ASR 后，本文件整体删除即可。
 */

type Seg = TranscribeResult['segments'][number]

function transcript(duration: number, segments: Seg[]): TranscribeResult {
  return { duration, segments, text: segments.map((s) => s.text).join('') }
}

/* 高等数学（上）：导数 —— 含例题讲解、重复讲解、被截断的题目 */
export const calculus = transcript(5280, [
  {
    start: 0,
    end: 34,
    speaker: '教师',
    text: '同学们，把上节课的极限笔记翻出来。今天进入导数，先把定义念一遍：函数在某点的导数，就是差商当增量趋于零时的极限。',
  },
  {
    start: 34,
    end: 78,
    speaker: '教师',
    text: '例题一，设 f(x) 等于 x 的平方乘以 sin 1/x，当 x 不等于零；f(x) 等于零，当 x 等于零。求 f 在零点处的导数。这道题不能直接套求导公式，因为函数在零点是用分段方式定义的。',
  },
  {
    start: 78,
    end: 126,
    speaker: '教师',
    text: '解：按定义写差商，f(x) 减 f(0) 再除以 x 减 0，就是 x 乘以 sin 1/x。因为 sin 1/x 有界，x 是无穷小，无穷小乘有界量还是无穷小，所以极限等于零。答案是 0，也就是说 f 在零点可导，导数等于零。',
  },
  {
    start: 126,
    end: 152,
    speaker: '学生',
    text: '老师，那这里为什么不能用乘积求导法则？我算出来是 2x sin 1/x 减 cos 1/x，后面那项极限不存在。',
  },
  {
    start: 152,
    end: 196,
    speaker: '教师',
    text: '问得好。求导法则的前提是函数在这一点邻域内都能导，而 cos 1/x 在零点震荡，根本没法用。刚才那道题我们用夹逼再讲一遍：把差商的绝对值放缩到 x，x 趋于零时上下极限都是零，导数存在且等于零。',
  },
  {
    start: 196,
    end: 240,
    speaker: '教师',
    text: '第二道计算题，求极限当 x 趋于零时，e 的 x 次方减一再减 x，整体除以 x 的平方，把分子用泰勒展开到二阶，条件是……条件我念到这儿，录音好像断了一下，回头我再补。',
  },
  {
    start: 240,
    end: 268,
    speaker: '教师',
    text: '思考一下，为什么可导一定连续，连续却不一定可导？这个问题下次上课我要随机点人回答。',
  },
  {
    start: 268,
    end: 312,
    speaker: '教师',
    text: '课堂练习，把习题二第 3 题做一下：求曲线 y 等于 x 的三次方在 x 等于二处的切线方程。先求导得 3 x 平方，代 x 等于二得斜率十二，切点纵坐标是八，用点斜式写出切线。',
  },
  {
    start: 312,
    end: 340,
    speaker: '教师',
    text: '这道题答案给出来：y 等于 12x 减 16。别忘检验切点确实在曲线上。',
  },
  {
    start: 340,
    end: 372,
    speaker: '教师',
    text: '课后作业是习题二的第 5 题和第 7 题，第 7 题要用到隐函数求导，下次上课前交。',
  },
])

/* 数据结构：二叉树遍历 —— 含选择题、填空题 */
export const dataStructure = transcript(4500, [
  {
    start: 0,
    end: 30,
    speaker: '教师',
    text: '今天讲二叉树的遍历。先回顾性质：第 i 层最多 2 的 i 减 1 次方个结点，深度为 k 的二叉树最多 2 的 k 次方减 1 个结点。',
  },
  {
    start: 30,
    end: 76,
    speaker: '教师',
    text: '例题二，已知一棵二叉树的先序序列是 A B D E C F，中序序列是 D B E A C F，请画出这棵树并写出后序序列。',
  },
  {
    start: 76,
    end: 130,
    speaker: '教师',
    text: '解：先序第一个元素 A 是根，回到中序里找 A，左边 D B E 是左子树，右边 C F 是右子树。左子树先序是 B D E，所以 B 是左孩子，D 是它的左孩子，E 是它的右孩子。右子树先序 C F，C 是根，F 是右孩子。后序序列是 D E B F C。',
  },
  {
    start: 130,
    end: 152,
    speaker: '教师',
    text: '答案是后根左右，也就是 D E B F C。刚才那道题我们再算一遍，把每个子树的区间标出来，这样不容易错。',
  },
  {
    start: 152,
    end: 196,
    speaker: '教师',
    text: '选择题，看黑板上这道题：设二叉树有 n 个结点，用二叉链表存储，则空链域的个数是多少？A．n 减 1；B．n；C．n 加 1；D．2n。',
  },
  {
    start: 196,
    end: 224,
    speaker: '教师',
    text: '总链域是 2n 个，被用掉的指针是 n 减 1 个，所以空链域是 2n 减 n 减 1，等于 n 加 1。选 C。',
  },
  {
    start: 224,
    end: 262,
    speaker: '教师',
    text: '填空题，线索二叉树中，结点设置两个标志位 ltag 和 rtag，当 ltag 等于零时表示左孩子指向（　　），当 ltag 等于一时表示左指针存放（　　）。',
  },
  {
    start: 262,
    end: 288,
    speaker: '教师',
    text: '答案第一个空填左孩子，第二个空填前驱。这个点选择题也常考，大家记一下。',
  },
  {
    start: 288,
    end: 320,
    speaker: '学生',
    text: '老师，中序线索化之后还能不能退回原来的树结构？',
  },
  {
    start: 320,
    end: 344,
    speaker: '教师',
    text: '课堂练习，把实验指导第三页的层次遍历写一下，用队列实现，注意入队顺序决定输出顺序。',
  },
])

/* 大学物理：动量定理 —— 计算题 + 证明题 + 只提问不给答案 */
export const physics = transcript(4320, [
  {
    start: 0,
    end: 28,
    speaker: '教师',
    text: '上节课我们学了牛顿第二定律，今天把力对时间的累积效应写成动量定理。合外力的冲量等于动量的增量。',
  },
  {
    start: 28,
    end: 74,
    speaker: '教师',
    text: '例题三，质量 2 千克的小球以 4 米每秒的速度水平撞向墙面，反弹速度大小 3 米每秒，接触时间 0.1 秒，求小球受到墙面的平均冲力。',
  },
  {
    start: 74,
    end: 122,
    speaker: '教师',
    text: '解：先规定正方向，取初速度方向为正。初动量是 8 千克米每秒，末动量是负 6 千克米每秒，动量增量是负 14 千克米每秒。除以时间 0.1 秒，平均作用力是负 140 牛，负号表示方向与初速度相反。',
  },
  {
    start: 122,
    end: 140,
    speaker: '教师',
    text: '答案是 140 牛，方向与初速度相反。注意这道题最容易错的地方就是把末动量的正负号丢掉。',
  },
  {
    start: 140,
    end: 186,
    speaker: '教师',
    text: '证明题，求证：内力不改变质点系的总动量。我们从牛顿第三定律出发，把成对内力对时间积分，两两相消就得到结论。',
  },
  {
    start: 186,
    end: 210,
    speaker: '教师',
    text: '谁来上黑板把这个证明写一下？写完大家对照自己的推导。',
  },
  {
    start: 210,
    end: 248,
    speaker: '教师',
    text: '那大家想一想，火箭在真空中加速靠的是什么？这个问题我留给大家，下节课开头提问，先把思路写在笔记本上。',
  },
  {
    start: 248,
    end: 292,
    speaker: '教师',
    text: '课堂练习，一个 0.5 千克的球从 5 米高自由下落，与地面碰撞后反弹到 3.2 米，求地面对球的冲量。取 g 等于 10 米每秒平方，先算碰地前后速度，再算动量变化。',
  },
  {
    start: 292,
    end: 316,
    speaker: '教师',
    text: '结果等于 4.5 牛秒，方向竖直向上。',
  },
  {
    start: 316,
    end: 340,
    speaker: '学生',
    text: '老师，冲量是矢量还是标量？为什么刚才要规定正方向？',
  },
])

/* 大学英语（三）写作：纯理论讲解，一节课没有题目 */
export const english = transcript(3900, [
  {
    start: 0,
    end: 32,
    speaker: '教师',
    text: 'Today we talk about the argumentative paragraph. 议论文段落的骨架是观点句、支撑句和结论句，三者缺一不可。',
  },
  {
    start: 32,
    end: 70,
    speaker: '教师',
    text: '观点句要能争议。如果一句话所有人都天然同意，它就不是 topic sentence，只是背景信息。',
  },
  {
    start: 70,
    end: 118,
    speaker: '教师',
    text: '支撑句常见有三种：数据、事例、因果解释。阅卷老师看的不是你写了多少，而是每一条是否真的服务于观点句。',
  },
  {
    start: 118,
    end: 160,
    speaker: '教师',
    text: '连接词决定段落的气口。however 转折，therefore 结论，in particular 举例，不要一整段全是 and 和 also。',
  },
  {
    start: 160,
    end: 200,
    speaker: '教师',
    text: '结论句不要重复观点句的原话，最好把讨论拉回更大的语境，说明这条观点为什么值得被认真对待。',
  },
  {
    start: 200,
    end: 236,
    speaker: '教师',
    text: '大家课后把范文第二段朗读三遍，下节课我们逐句分析它的论证结构。',
  },
])

/* 微观经济学：边际效用 —— 理论推导为主，无题目 */
export const economics = transcript(4020, [
  {
    start: 0,
    end: 34,
    speaker: '教师',
    text: '这一节讲边际效用递减。注意它描述的是同一时间内连续消费同一商品时，新增一单位带来的满足感下降。',
  },
  {
    start: 34,
    end: 76,
    speaker: '教师',
    text: '总效用曲线向上凸，边际效用就是它在该点的斜率，斜率越来越小，所以边际效用曲线向下倾斜。',
  },
  {
    start: 76,
    end: 120,
    speaker: '教师',
    text: '消费者均衡的条件是每一块钱花在任何商品上带来的边际效用相等。这个条件说明的是资源配置，而不是商品本身的重要程度。',
  },
  {
    start: 120,
    end: 164,
    speaker: '教师',
    text: '为什么钻石比水贵？因为价格取决于边际效用而不是总效用，水的边际效用很低，钻石稀缺所以边际效用高。',
  },
  {
    start: 164,
    end: 200,
    speaker: '教师',
    text: '下节课我们讨论无差异曲线和预算约束，先把这节的图示在脑子里过一遍。',
  },
])

/** 课程关键词 → 转录稿，供上传流程按所选课程取用 */
const BY_KEYWORD: { keys: string[]; value: TranscribeResult }[] = [
  { keys: ['数学', '微积分', '导数', '高数'], value: calculus },
  { keys: ['数据结构', '算法', '二叉树', '计算机'], value: dataStructure },
  { keys: ['物理', '力学', '动量'], value: physics },
  { keys: ['英语', '写作', 'cet'], value: english },
  { keys: ['经济', '微观', '效用'], value: economics },
]

/** 演示笔记 id → 转录稿，首次播种时用来生成课堂题目 */
export const noteTranscripts: Record<string, TranscribeResult> = {
  'note-001': calculus,
  'note-002': dataStructure,
  'note-003': physics,
  'note-004': english,
  'note-005': economics,
}

/** 按课程名 / 文件名挑一份转录稿；挑不到就用导数那节 */
export function pickTranscript(courseName?: string, fileName?: string): TranscribeResult {
  const hay = `${courseName ?? ''} ${fileName ?? ''}`.toLowerCase()
  for (const item of BY_KEYWORD) {
    if (item.keys.some((k) => hay.includes(k.toLowerCase()))) return item.value
  }
  return calculus
}
