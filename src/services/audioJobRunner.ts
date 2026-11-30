import type {
  AudioJob,
  AudioJobCreated,
  AudioJobStatus,
  ClassNote,
  ClassQuestion,
  GenerateNoteRequest,
  NotePatchRequest,
  PendingJob,
  TranscribeResult,
  UploadedFileMeta,
} from '../types'
import { ApiError, isTransientError } from './apiError'
import { extractQuestionsFromTranscript } from './classQuestionService'

/**
 * 真实模式的任务驱动核心（与 React 无关，便于单测）。
 *
 * 一条 jobId 贯穿：
 *   POST /asr（快速返回 jobId）
 *   → 每 2.5 秒 GET /jobs/{jobId}
 *   → ASR 成功后 GET /jobs/{jobId}/transcript
 *   → POST /notes/generate（带 jobId）
 *   → classQuestionService 从真实转录识别题目
 *   → PATCH /notes/{id}（带 classQuestions + jobId）
 *   → 再确认任务 completed 后才允许 UI 显示「成功」
 *
 * 铁律：
 * - 后端 progress 为 null 时只报「不确定进度」，绝不自己编百分比；
 * - 网络抖动最多静默重试 3 次，业务失败 / 404 / 409 立即中止；
 * - 任务未 completed 前，任何一步都不能当作成功。
 */

export const DEFAULT_POLL_INTERVAL_MS = 2500
export const DEFAULT_JOB_TIMEOUT_MS = 60 * 60 * 1000
const MAX_TRANSIENT_RETRIES = 3

/** 真实后端需要的最小接口集合（httpAiService 满足） */
export interface AudioJobApi {
  submitAudioJob(file: UploadedFileMeta | null, hint?: { courseName?: string }): Promise<AudioJobCreated>
  getAudioJob(jobId: string): Promise<AudioJob>
  getJobTranscript(jobId: string): Promise<TranscribeResult>
  generateNote(req: GenerateNoteRequest): Promise<ClassNote>
  updateNote(noteId: string, patch: NotePatchRequest): Promise<ClassNote>
  getNote?(noteId: string): Promise<ClassNote>
}

/** 后端状态 → 前端五个阶段（0 upload | 1 transcribe | 2 analyze | 3 compose | 4 done） */
const STAGE_BY_STATUS: Record<AudioJobStatus, number> = {
  uploaded: 0,
  extracting_audio: 0,
  uploading_to_oss: 0,
  submitting_asr: 1,
  transcribing: 1,
  generating_note: 2,
  extracting_questions: 3,
  completed: 4,
  failed: 0,
}

export function audioStatusToStage(status: AudioJobStatus): number {
  return STAGE_BY_STATUS[status] ?? 0
}

/** ASR 成功：可以取回真实转写并进入笔记生成 */
export function isTranscriptReady(status: AudioJobStatus): boolean {
  return status === 'generating_note' || status === 'extracting_questions' || status === 'completed'
}

export interface AudioProgressView {
  stageIndex: number
  /** 后端没给百分比时固定为 0，但 indeterminate=true，界面禁止显示这个数字 */
  percent: number
  stagePercent: number
  indeterminate: boolean
}

/** 真实任务 → 进度视图；没有精确百分比绝不推算 */
export function progressFromAudioJob(job: AudioJob): AudioProgressView {
  const completed = job.status === 'completed'
  return {
    stageIndex: audioStatusToStage(job.status),
    percent: job.progress ?? (completed ? 100 : 0),
    stagePercent: job.stagePercent ?? 0,
    indeterminate: job.progress === null && !completed,
  }
}

const STATUS_LOG: Record<AudioJobStatus, string> = {
  uploaded: '任务已入库，等待处理',
  extracting_audio: '正在用 FFmpeg 提取视频音轨（仅提取声音，不解析画面）…',
  uploading_to_oss: '正在把音频上传到私有 OSS…',
  submitting_asr: '上传完成，正在提交 Paraformer 转写任务…',
  transcribing: 'Paraformer 正在识别课堂语音（服务端异步任务）…',
  generating_note: '语音转写完成，准备生成结构化笔记',
  extracting_questions: '正在从真实转录中识别课堂题目',
  completed: '任务完成，笔记与课堂题目均已保存',
  failed: '任务失败',
}

/** 后端原始状态 → 面向用户的中文阶段（真实模式进度页据此区分「课堂题目提取中」） */
const STATUS_LABEL: Record<AudioJobStatus, string> = {
  uploaded: '音频上传中',
  extracting_audio: '视频音轨提取中',
  uploading_to_oss: '音频上传中',
  submitting_asr: '语音识别中',
  transcribing: '语音识别中',
  generating_note: 'AI 整理笔记中',
  extracting_questions: '课堂题目提取中',
  completed: '任务完成',
  failed: '任务失败',
}

export function jobStatusLabel(status: AudioJobStatus): string {
  return STATUS_LABEL[status] ?? '处理中'
}

function abortError(): DOMException {
  return new DOMException('已取消', 'AbortError')
}

/** 默认轮询间隔；可用 VITE_JOB_POLL_INTERVAL_MS 覆盖（2–3 秒是推荐值） */
export function defaultPollIntervalMs(): number {
  const raw = Number(import.meta.env.VITE_JOB_POLL_INTERVAL_MS)
  return Number.isFinite(raw) && raw >= 1000 ? raw : DEFAULT_POLL_INTERVAL_MS
}

/** 前端等待上限，默认 60 分钟（大于后端 Paraformer 30 分钟超时）；可用 VITE_JOB_TIMEOUT_SECONDS 覆盖 */
export function defaultJobTimeoutMs(): number {
  const raw = Number(import.meta.env.VITE_JOB_TIMEOUT_SECONDS)
  return Number.isFinite(raw) && raw > 0 ? raw * 1000 : DEFAULT_JOB_TIMEOUT_MS
}

export function sleepWithAbort(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(abortError())
      return
    }
    const timer = setTimeout(() => {
      cleanup()
      resolve()
    }, ms)
    const onAbort = () => {
      cleanup()
      reject(abortError())
    }
    const cleanup = () => {
      clearTimeout(timer)
      signal?.removeEventListener('abort', onAbort)
    }
    signal?.addEventListener('abort', onAbort, { once: true })
  })
}

function jobFailure(job: AudioJob): ApiError {
  const code = job.errorCode || 'job_failed'
  const reason = job.errorMessage || job.error || '音视频任务失败，后端未提供具体原因'
  return new ApiError(`音视频任务失败（${code}）：${reason}`, {
    status: 0,
    code,
    details: { jobId: job.jobId, status: job.status },
  })
}

function timeoutFailure(timeoutMs: number): ApiError {
  const minutes = Math.max(1, Math.round(timeoutMs / 60000))
  return new ApiError(
    `等待任务超时（${minutes} 分钟）。任务可能仍在后台处理，刷新页面可用同一任务号继续查看；本次不会自动当作成功。`,
    { status: 0, code: 'job_timeout' },
  )
}

export interface PollOptions {
  pollIntervalMs?: number
  timeoutMs?: number
  signal?: AbortSignal
  now?: () => number
  sleep?: (ms: number, signal?: AbortSignal) => Promise<void>
  onStatus?: (job: AudioJob) => void
  /** 网络抖动重试时回调（attempt 从 1 开始） */
  onRetry?: (error: unknown, attempt: number, max: number) => void
}

interface ResolvedPollOptions extends PollOptions {
  pollIntervalMs: number
  timeoutMs: number
  now: () => number
  sleep: (ms: number, signal?: AbortSignal) => Promise<void>
}

function resolvePollOptions(options: PollOptions = {}): ResolvedPollOptions {
  return {
    ...options,
    pollIntervalMs: options.pollIntervalMs ?? defaultPollIntervalMs(),
    timeoutMs: options.timeoutMs ?? defaultJobTimeoutMs(),
    now: options.now ?? Date.now,
    sleep: options.sleep ?? sleepWithAbort,
  }
}

/**
 * 轮询直到状态满足 ready；遇到 failed / 业务错误 / 超时立即抛错。
 * 网络类错误最多连续重试 3 次，之后如实失败（不伪造成功）。
 */
export async function pollAudioJob(
  api: Pick<AudioJobApi, 'getAudioJob'>,
  jobId: string,
  ready: (status: AudioJobStatus) => boolean,
  options: PollOptions = {},
): Promise<AudioJob> {
  const opts = resolvePollOptions(options)
  const started = opts.now()
  let transient = 0

  for (;;) {
    if (opts.signal?.aborted) throw abortError()
    if (opts.now() - started > opts.timeoutMs) throw timeoutFailure(opts.timeoutMs)

    let snapshot: AudioJob
    try {
      snapshot = await api.getAudioJob(jobId)
      transient = 0
    } catch (err) {
      if (isTransientError(err) && transient < MAX_TRANSIENT_RETRIES) {
        transient += 1
        opts.onRetry?.(err, transient, MAX_TRANSIENT_RETRIES)
        await opts.sleep(opts.pollIntervalMs, opts.signal)
        continue
      }
      throw err
    }

    opts.onStatus?.(snapshot)
    if (snapshot.status === 'failed') throw jobFailure(snapshot)
    if (ready(snapshot.status)) return snapshot
    await opts.sleep(opts.pollIntervalMs, opts.signal)
  }
}

/** 提交后等待 ASR 成功并取回真实转写（转写下载也做同样的网络抖动重试） */
export async function waitForTranscript(
  api: Pick<AudioJobApi, 'getAudioJob' | 'getJobTranscript'>,
  jobId: string,
  options: PollOptions = {},
): Promise<{ job: AudioJob; transcript: TranscribeResult }> {
  const opts = resolvePollOptions(options)
  const job = await pollAudioJob(api, jobId, isTranscriptReady, opts)

  let transient = 0
  for (;;) {
    if (opts.signal?.aborted) throw abortError()
    try {
      const transcript = await api.getJobTranscript(jobId)
      return { job, transcript }
    } catch (err) {
      if (isTransientError(err) && transient < MAX_TRANSIENT_RETRIES) {
        transient += 1
        opts.onRetry?.(err, transient, MAX_TRANSIENT_RETRIES)
        await opts.sleep(opts.pollIntervalMs, opts.signal)
        continue
      }
      throw err
    }
  }
}

export interface RunAudioJobOptions extends PollOptions {
  job: PendingJob
  api: AudioJobApi
  /** 新任务创建后回调，调用方应把 jobId 写进 PendingJob 以便刷新恢复 */
  onJobId?: (jobId: string) => void
  onLog?: (line: string) => void
  onTranscript?: (transcript: TranscribeResult) => void
  /** 笔记生成 / 题目回存后各回调一次，调用方可以立即展示与本地保存 */
  onNote?: (note: ClassNote) => void
  onQuestions?: (questions: ClassQuestion[]) => void
  /** 测试注入；默认就是 classQuestionService 的规则引擎 */
  extractQuestions?: (transcript: TranscribeResult) => ClassQuestion[]
  /** 刷新恢复：从本地存储找已保存的笔记 */
  recoverNote?: (noteId: string) => ClassNote | null
}

/**
 * 真实模式完整链路。返回最终笔记；若任务此前已完成但本地没有正文，
 * 返回 null（此时仍应展示「已完成」，只是没有可跳转的笔记对象）。
 */
export async function runAudioJob(options: RunAudioJobOptions): Promise<ClassNote | null> {
  const { job, api } = options
  const opts = resolvePollOptions(options)
  const log = (line: string) => options.onLog?.(line)
  const extract = options.extractQuestions ?? extractQuestionsFromTranscript
  const seen = new Set<AudioJobStatus>()
  const started = opts.now()
  const remaining = () => Math.max(0, opts.timeoutMs - (opts.now() - started))

  const report = (snapshot: AudioJob) => {
    if (!seen.has(snapshot.status)) {
      seen.add(snapshot.status)
      log(STATUS_LOG[snapshot.status])
    }
    options.onStatus?.(snapshot)
  }

  let jobId = job.jobId
  if (!jobId) {
    const mediaLabel = job.file?.kind === 'video' ? '视频' : '音频'
    log(`正在提交${mediaLabel}任务（上传私有 OSS → 提交 Paraformer）…`)
    const created = await api.submitAudioJob(job.file, { courseName: job.courseName })
    jobId = created.jobId
    options.onJobId?.(jobId)
    log(`任务已创建：${jobId}`)
  } else {
    log(`按任务号恢复：${jobId}`)
  }

  const { job: snapshot, transcript } = await waitForTranscript(api, jobId, {
    ...opts,
    timeoutMs: remaining(),
    onStatus: report,
    onRetry: options.onRetry,
  })
  options.onTranscript?.(transcript)
  log(
    `转写完成：${transcript.text.length} 字 / ${transcript.segments.length} 段` +
      `（${Math.round(transcript.duration)} 秒）`,
  )

  const tryLoadNote = async (noteId: string): Promise<ClassNote | null> => {
    const local = options.recoverNote?.(noteId)
    if (local) return local
    if (!api.getNote) return null
    try {
      return await api.getNote(noteId)
    } catch (err) {
      log(`读取已保存笔记失败（${(err as Error)?.message ?? '未知错误'}），稍后可在「我的笔记」查看`)
      return null
    }
  }

  // 刷新恢复：任务已经完成，直接找回笔记，绝不重复生成
  if (snapshot.status === 'completed') {
    const existing = snapshot.noteId ? await tryLoadNote(snapshot.noteId) : null
    if (existing) {
      options.onNote?.(existing)
      log('任务此前已完成，已读取保存的笔记')
    } else {
      log('任务此前已完成，但未找到笔记正文；请到「我的笔记」查看')
    }
    return existing
  }

  // 刷新恢复：笔记已生成、题目尚未回存 → 取回已生成笔记继续，避免重复生成
  let generated: ClassNote | null = null
  if (snapshot.status === 'extracting_questions' && snapshot.noteId) {
    generated = await tryLoadNote(snapshot.noteId)
    if (generated) {
      options.onNote?.(generated)
      log('任务已生成笔记，继续识别课堂题目')
    }
  }

  if (!generated) {
    log('正在调用 AI 生成结构化笔记（转录原文为唯一内容来源）…')
    generated = await api.generateNote({
      courseName: job.courseName,
      chapterLabel: job.chapterLabel,
      style: job.style,
      mode: job.mode,
      file: job.file ?? undefined,
      transcript,
      jobId,
    })
    options.onNote?.(generated)
    log(`笔记已生成：${generated.title}（${generated.chapters.length} 个章节）`)
  }

  log('正在从真实转录中识别课堂题目…')
  const questions = extract(transcript)
  options.onQuestions?.(questions)
  const review = questions.filter((q) => q.needs_review).length
  log(
    questions.length
      ? `识别到 ${questions.length} 道课堂题目${review ? `，其中 ${review} 道建议核对原声` : ''}`
      : '真实转录中未识别到课堂题目，本份笔记不添加题目模块',
  )

  log('正在把课堂题目保存到笔记…')
  const saved = await api.updateNote(generated.id, { classQuestions: questions, jobId })
  options.onNote?.(saved)

  // 保存成功不等于任务完成：必须以后端 completed 为准，避免把半截任务显示成成功
  const completed = await pollAudioJob(api, jobId, (status) => status === 'completed', {
    ...opts,
    timeoutMs: remaining(),
    onStatus: report,
    onRetry: options.onRetry,
  })
  report(completed)
  return saved
}