/**
 * ApocNote（启示录-课迹）—— 全局类型定义
 *
 * 这里是前端与后续真实 AI 服务之间的「数据契约」。
 * 接入真实 API 时，后端返回的 JSON 只需满足这些结构即可无缝替换模拟数据。
 */

/* ------------------------------------------------------------------ */
/* 基础枚举（使用字面量联合类型，兼容 erasableSyntaxOnly）              */
/* ------------------------------------------------------------------ */

/** 笔记排版风格 */
export type NoteStyle = 'standard' | 'elegant' | 'book' | 'lively'

/** 笔记详细程度 */
export type NoteMode = 'detailed' | 'concise'

/** 媒体类型 */
export type MediaKind = 'audio' | 'video'

/** 题目类型 */
export type QuestionType = 'choice' | 'fill' | 'short'

/** 生成任务状态（前端展示用：Mock 与真实模式共用） */
export type JobStatus = 'idle' | 'running' | 'success' | 'error'

/**
 * 第四阶段后端持久化音频任务状态（与 backend JobStatus 的 8 个值一致）。
 * 一条 jobId 贯穿：上传 → OSS → Paraformer → 笔记生成 → 课堂题目 → 完成。
 */
export type AudioJobStatus =
  | 'uploaded'
  | 'extracting_audio'
  | 'uploading_to_oss'
  | 'submitting_asr'
  | 'transcribing'
  | 'generating_note'
  | 'extracting_questions'
  | 'completed'
  | 'failed'

/* ------------------------------------------------------------------ */
/* 课程 / 文件                                                         */
/* ------------------------------------------------------------------ */

export interface Course {
  id: string
  name: string
  teacher: string
  code: string
  /** Tailwind 色相标识，用于课程头像：blue | violet | emerald | amber | rose | cyan */
  accent: string
  lessonCount: number
  category: string
}

/** 上传文件的元信息（文件内容本身不做持久化） */
export interface UploadedFileMeta {
  name: string
  size: number
  type: string
  kind: MediaKind
  /** 由前端读取音视频元数据得到的时长（秒），取不到时为 0 */
  duration: number
}

/* ------------------------------------------------------------------ */
/* 笔记内容模型                                                        */
/* ------------------------------------------------------------------ */

/** 公式：display 使用受限的类 LaTeX 文本，支持 ^{ } _{ } \frac{a}{b} \sqrt{x} */
export interface Formula {
  id: string
  name: string
  display: string
  /** 使用条件 / 变量说明 */
  note?: string
}

export interface KnowledgeItem {
  id: string
  title: string
  /** 定义 / 结论正文，一段一条 */
  paragraphs: string[]
  bullets?: string[]
  /** 引用 formulas 中的 id */
  formulaRefs?: string[]
  /** 仅在「详细笔记」模式下展示 */
  detailOnly?: boolean
}

export interface SolvedExample {
  id: string
  title: string
  /** 考点标签 */
  topic: string
  problem: string
  /** 解题步骤，一步一条 */
  steps: string[]
  answer: string
  /** 思路点拨 */
  hint?: string
  /** 类似练习 */
  variation?: string
}

export interface Pitfall {
  id: string
  title: string
  /** 常见错误做法 */
  wrong: string
  /** 正确做法 */
  right: string
  reason: string
}

export type NoteBlock =
  | { id: string; type: 'text'; heading?: string; paragraphs: string[]; detailOnly?: boolean }
  | { id: string; type: 'knowledge'; heading?: string; items: KnowledgeItem[]; detailOnly?: boolean }
  | { id: string; type: 'formula'; heading?: string; items: Formula[] }
  | { id: string; type: 'example'; heading?: string; items: SolvedExample[] }
  | { id: string; type: 'pitfall'; heading?: string; items: Pitfall[] }
  | {
      id: string
      type: 'list'
      heading?: string
      ordered: boolean
      items: string[]
      detailOnly?: boolean
    }
  | {
      id: string
      type: 'table'
      heading?: string
      columns: string[]
      rows: string[][]
      caption?: string
      detailOnly?: boolean
    }
  | { id: string; type: 'callout'; tone: 'tip' | 'warn' | 'note'; heading: string; content: string }

export interface NoteChapter {
  id: string
  title: string
  /** 预计讲解时长，例如「12 分钟」 */
  minutes?: number
  blocks: NoteBlock[]
}

/* ------------------------------------------------------------------ */
/* 课堂题目自动整理（从转录原文识别，与「智能题库」互不混用）           */
/* ------------------------------------------------------------------ */

/** 题型：与后端约定的中文字面量保持一致 */
export type ClassQuestionType = '选择题' | '填空题' | '计算题' | '证明题' | '简答题' | '其他'

/** 题目来源：只允许这四类，PPT 展示但被念出来的题归入课堂例题 */
export type ClassQuestionSource = '课堂例题' | '课堂练习' | '课后作业' | '课堂提问'

/** 识别置信度 */
export type QuestionConfidence = 'high' | 'medium' | 'low'

/**
 * 一道被识别出来的课堂题目。
 * 字段命名沿用后端 JSON 契约（snake_case），前端直接透传，避免二次映射丢信息。
 * 铁律：answer / solution 只在课堂明确给出时非空，AI 推测一律为 null。
 */
export interface ClassQuestion {
  question_id: string
  question_type: ClassQuestionType
  question_source: ClassQuestionSource
  /** 尽量保留老师原本的表述 */
  question_content: string
  /** 选择题选项，无选项时为空数组 */
  options: QuestionOption[]
  /** 课堂中明确给出的答案，没有则为 null */
  answer: string | null
  /** 课堂中明确讲解的解题过程，没有则为 null */
  solution: string | null
  /** 题目出现的录音时间，HH:MM:SS */
  source_time: string
  /** 同一时间的秒数，供后续录音播放器直接定位 */
  source_start: number
  confidence: QuestionConfidence
  needs_review: boolean
  /** 转录原文依据，方便核对（也是「不得凭空补题」的证据） */
  evidence: string
  /** 同一道题被重复讲解时的其它时间点 */
  repeated_at?: string[]
  /** needs_review 为 true 时的原因 */
  review_reason?: string
}

/** 转录片段（ASR 返回的最小单位） */
export interface TranscriptSegment {
  start: number
  end: number
  speaker: string
  text: string
}

export interface ExtractClassQuestionsRequest {
  /** 唯一依据：原始转录。禁止只凭笔记摘要出题 */
  transcript: TranscribeResult
  noteId?: string
  courseName?: string
}

export interface ClassNote {
  id: string
  title: string
  courseId: string
  courseName: string
  chapterLabel: string
  lessonDate: string
  style: NoteStyle
  mode: NoteMode
  /** 课堂摘要 */
  summary: string
  keywords: string[]
  teacher: string
  /** 录音时长（秒） */
  audioDuration: number
  /** 唯一内容来源：公式 / 例题 / 易错点都写在所属章节的 block 里 */
  chapters: NoteChapter[]
  /** 本节总结 */
  keyTakeaways: string[]
  /** 课后作业 / 待办 */
  homework?: string[]
  /**
   * 课堂例题与习题：由 services/classQuestionService 从转录原文识别得到。
   * 空数组或 undefined 都表示「本节课没识别到题目」，阅读器不渲染该模块。
   */
  classQuestions?: ClassQuestion[]
  /** 本次整理使用的转录片段，题目识别与回听定位都依赖它 */
  transcript?: TranscriptSegment[]
  createdAt: number
  updatedAt: number
  source?: UploadedFileMeta
}

/* ------------------------------------------------------------------ */
/* 题库                                                                */
/* ------------------------------------------------------------------ */

export interface QuestionOption {
  key: string
  text: string
}

export interface Question {
  id: string
  type: QuestionType
  stem: string
  options?: QuestionOption[]
  /** 正确答案：choice 为选项 key；fill 用 ||| 分隔多空；short 为参考答案 */
  answer: string
  analysis: string
  knowledgePoint: string
  difficulty: 1 | 2 | 3
  /** 出题来源笔记 id */
  noteId?: string
  courseName?: string
}

/* ------------------------------------------------------------------ */
/* AI 服务契约（后续替换为真实 API 的唯一接口）                         */
/* ------------------------------------------------------------------ */

export interface GenerateNoteRequest {
  courseName: string
  courseId?: string
  chapterLabel?: string
  style: NoteStyle
  mode: NoteMode
  file?: UploadedFileMeta
  /** 真实接入时传给 ASR 的原始文件，模拟阶段可为空 */
  raw?: File | null
  /**
   * 上一步 ASR 的转录结果。
   * 课堂题目识别必须以它为唯一依据，缺省时后端需要自行取回转写稿。
   */
  transcript?: TranscribeResult | null
  /** 第四阶段：把本次笔记生成并入同一条音频任务链（来自 POST /asr） */
  jobId?: string
}

/**
 * PATCH /notes/{id} 的请求体（后端 NotePatchRequest）。
 * classQuestions 允许空数组：表示「真实转录里确实没有题目」，阅读器会隐藏该模块。
 */
export interface NotePatchRequest {
  title?: string
  chapterLabel?: string
  style?: NoteStyle
  mode?: NoteMode
  summary?: string
  keywords?: string[]
  teacher?: string
  chapters?: NoteChapter[]
  keyTakeaways?: string[]
  homework?: string[]
  classQuestions?: ClassQuestion[]
  jobId?: string
}

/** POST /asr 的快速响应：任务已入库，转写结果稍后轮询 */
export interface AudioJobCreated {
  jobId: string
  status: 'uploaded'
  message: string
}

/** GET /jobs/{job_id} 的响应（后端 JobView，camelCase） */
export interface AudioJob {
  jobId: string
  kind: string
  status: AudioJobStatus
  currentStage: string
  /** null 表示后端没有精确百分比，前端必须显示不确定进度 */
  progress: number | null
  stagePercent: number | null
  originalFilename: string
  fileSize: number
  fileType: string
  errorCode: string | null
  errorMessage: string | null
  stageIndex: number
  percent: number | null
  logs: string[]
  error: string | null
  noteId: string | null
  createdAt: number
  updatedAt: number
}

export interface TranscribeResult {
  text: string
  duration: number
  segments: TranscriptSegment[]
}

export interface GenerateQuestionRequest {
  noteId: string
  types: QuestionType[]
  count: number
  difficulty?: 1 | 2 | 3
}

export interface ApocNoteAIService {
  /**
   * 阶段一：语音转写（真实场景为 ASR 接口）。
   * hint.courseName 只用于模拟阶段挑选转写稿，真实后端按 fileId 取音频。
   */
  transcribe(
    file: UploadedFileMeta | null,
    onChunk?: (preview: string) => void,
    hint?: { courseName?: string },
  ): Promise<TranscribeResult>
  /** 阶段二：生成结构化笔记 */
  generateNote(req: GenerateNoteRequest): Promise<ClassNote>
  /** 阶段三：根据笔记生成题目 */
  generateQuestions(req: GenerateQuestionRequest): Promise<Question[]>
  /**
   * 阶段四：课堂题目自动整理。
   * 输入只有转录原文，输出必须是结构化 ClassQuestion[]；没识别到就返回空数组。
   */
  extractClassQuestions(req: ExtractClassQuestionsRequest): Promise<ClassQuestion[]>

  /* ---------------- 第四阶段：真实音频任务（仅 httpAiService 实现） ---------------- */
  /** 上传音频并创建 ASR 任务，快速返回 jobId；Mock 模式不实现 */
  submitAudioJob?(file: UploadedFileMeta | null, hint?: { courseName?: string }): Promise<AudioJobCreated>
  /** 轮询持久化任务状态（上传 / 转写 / 生成 / 题目 / 完成 / 失败） */
  getAudioJob?(jobId: string): Promise<AudioJob>
  /** 仅当 ASR 成功后才可取回转写；失败或未完成时后端返回 409 */
  getJobTranscript?(jobId: string): Promise<TranscribeResult>
  /** 保存课堂题目等用户编辑；带 jobId 时后端把任务链推进到 completed */
  updateNote?(noteId: string, patch: NotePatchRequest): Promise<ClassNote>
  /** 刷新后按 jobId 恢复：读取已落库的笔记 */
  getNote?(noteId: string): Promise<ClassNote>
}

/* ------------------------------------------------------------------ */
/* 生成进度                                                            */
/* ------------------------------------------------------------------ */

export type GenerationStageId = 'upload' | 'transcribe' | 'analyze' | 'compose' | 'done'

export type StageStatus = 'pending' | 'active' | 'done' | 'error'

export interface GenerationStage {
  id: GenerationStageId
  label: string
  desc: string
}

export interface GenerationProgress {
  status: JobStatus
  stageIndex: number
  /** 0 - 100 总进度；indeterminate 为 true 时禁止展示这个数字 */
  percent: number
  stagePercent: number
  /** 后端未提供精确百分比（真实模式），页面显示不确定进度 */
  indeterminate?: boolean
  /** 当前真实任务号（可用于刷新后恢复） */
  jobId?: string
  /** 真实模式下后端返回的原始任务状态，用于展示「课堂题目提取中」等精确阶段 */
  jobStatus?: AudioJobStatus
  /** 用户主动停止本地轮询（服务器端没有取消接口） */
  cancelled?: boolean
  /** 失败时的结构化错误码（如 job_failed / job_timeout / network_error） */
  errorCode?: string
  logs: string[]
  error?: string
}

/** 一次上传生成任务的上下文，跨页面传递并写入 LocalStorage */
export interface PendingJob {
  id: string
  courseName: string
  style: NoteStyle
  mode: NoteMode
  file: UploadedFileMeta | null
  chapterLabel?: string
  createdAt: number
  /** 任务来源：真实任务在切换模式后仍需保留，Mock 任务可安全清理 */
  source?: 'mock' | 'real'
  /** 第四阶段真实任务号：写入后刷新页面可继续轮询同一条任务 */
  jobId?: string
}

/* ------------------------------------------------------------------ */
/* 风格配置                                                            */
/* ------------------------------------------------------------------ */

export interface StyleMeta {
  id: NoteStyle
  name: string
  desc: string
  /** 预览用 Tailwind 类 */
  preview: string
}

export interface ModeMeta {
  id: NoteMode
  name: string
  desc: string
}
