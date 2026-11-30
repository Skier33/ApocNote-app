import { getRawFile } from './fileService'
import { classQuestionPrompt, normalizeClassQuestions } from './classQuestionService'
import { ApiError } from './apiError'
import { waitForTranscript, type AudioJobApi } from './audioJobRunner'
import type {
  AudioJob,
  AudioJobCreated,
  ClassNote,
  ClassQuestion,
  ExtractClassQuestionsRequest,
  GenerateNoteRequest,
  GenerateQuestionRequest,
  ApocNoteAIService,
  NotePatchRequest,
  Question,
  TranscribeResult,
} from '../types'

export { ApiError } from './apiError'

/**
 * 真实后端实现。
 *
 * 第四阶段接口：
 *   POST  {base}/asr                    multipart: file, meta, hint -> { jobId, status, message }
 *   POST  {base}/asr/video              视频：后端 FFmpeg 提取音轨后复用同一条 ASR/笔记链路
 *   GET   {base}/jobs/{job_id}          -> JobView（持久化任务状态）
 *   GET   {base}/jobs/{job_id}/transcript -> TranscribeResult（仅 ASR 成功后可用）
 *   POST  {base}/notes/generate         json: GenerateNoteRequest（带 jobId 并入任务链）
 *   GET   {base}/notes/{id}             -> ClassNote（刷新恢复）
 *   PATCH {base}/notes/{id}             json: 编辑字段 + classQuestions + jobId
 *   POST  {base}/questions/generate     json: GenerateQuestionRequest
 *   POST  {base}/questions/class        json: 转录原文 + 提示词
 *
 * 上传与长任务：前端不再逐阶段假装推进，而是轮询真实 jobId；
 * 所有耗时与状态均来自后端 SQLite 任务记录。
 */

export function apiBase(): string {
  return (import.meta.env.VITE_API_BASE ?? '').replace(/\/$/, '')
}

export function apiToken(): string {
  return import.meta.env.VITE_API_TOKEN ?? ''
}

/**
 * 后端错误统一成结构化对象，页面里既能读 message 也能按 code 分支。
 *
 * 后端（backend/app/services/errors.py）的信封是：
 *   {"error": {"code": "...", "message": "...", "path": "...", "details": [...]}}
 * 所以这里的取值顺序是「后端 message 优先 → 没有再退回状态码」，
 * 用户看到的是「未检测到 DASHSCOPE_API_KEY…」这种可操作的原因，而不是光一个 HTTP 503。
 *
 * status 约定：真实 HTTP 状态码；连不上后端（fetch 直接 reject）时为 0。
 * code 约定：后端给的 code（如 qwen_not_configured / oss_not_configured），
 * 后端没给时用 http_<状态码>，网络层失败用 network_error。
 * 原始错误挂在 Error.cause 上，排查时能翻到，但不会拼进给用户看的 message。
 *
 * ApiError 本身定义在 ./apiError，这里重新导出以保持既有 import 路径不变。
 */

const SNIPPET_LIMIT = 160

function snippet(text: string): string {
  return text.replace(/\s+/g, ' ').trim().slice(0, SNIPPET_LIMIT)
}

type ErrorEnvelope = { error?: { code?: unknown; message?: unknown; details?: unknown } }

async function toApiError(path: string, res: Response): Promise<ApiError> {
  const fallbackCode = `http_${res.status}`
  let raw = ''
  try {
    raw = await res.text()
  } catch (err) {
    // 响应体都读不出来（例如连接被中途切断）：保留状态码，不编造原因
    return new ApiError(`${path} 请求失败：${res.status} ${res.statusText}（响应体无法读取）`, {
      status: res.status,
      code: fallbackCode,
      cause: err,
    })
  }

  let envelope: ErrorEnvelope | null = null
  try {
    const parsed: unknown = JSON.parse(raw)
    if (parsed && typeof parsed === 'object' && 'error' in parsed) envelope = parsed as ErrorEnvelope
  } catch {
    envelope = null // 网关的 HTML 错误页、纯文本等，走下面的兜底
  }

  const errorBody = envelope?.error
  if (errorBody) {
    const code = typeof errorBody.code === 'string' && errorBody.code ? errorBody.code : fallbackCode
    const message = typeof errorBody.message === 'string' ? errorBody.message.trim() : ''
    if (message) {
      return new ApiError(`${path} 请求失败（${res.status} ${code}）：${message}`, {
        status: res.status,
        code,
        details: errorBody.details,
      })
    }
  }

  const shown = snippet(raw)
  return new ApiError(
    `${path} 请求失败：${res.status} ${res.statusText || '无错误信息'}${shown ? `（响应不是约定的错误结构，片段：${shown}）` : ''}`,
    { status: res.status, code: fallbackCode },
  )
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const base = apiBase()
  if (!base) throw new ApiError('未配置 VITE_API_BASE，无法调用真实接口', { status: 0, code: 'api_base_missing' })
  const headers = new Headers(init.headers)
  headers.set('Accept', 'application/json')
  if (apiToken()) headers.set('Authorization', `Bearer ${apiToken()}`)
  if (init.body && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }
  const url = `${base}${path}`
  let res: Response
  try {
    res = await fetch(url, { ...init, headers })
  } catch (err) {
    // fetch 直接 reject = 请求根本没拿到响应：断网、后端没起、地址写错、被浏览器/代理拦截
    const reason = err instanceof Error ? err.message : String(err)
    throw new ApiError(
      `连不上后端 ${url}（${reason || '网络错误'}）。请确认后端已启动、VITE_API_BASE 是否正确，以及本机代理没有拦截该请求。`,
      { status: 0, code: 'network_error', cause: err },
    )
  }
  if (!res.ok) throw await toApiError(path, res)
  return (await res.json()) as T
}

function submitAudioJob(
  file: UploadedFileMetaArg,
  hint?: { courseName?: string },
): Promise<AudioJobCreated> {
  const raw = getRawFile()
  const isVideo = file?.kind === 'video'
  if (!raw) {
    return Promise.reject(
      new ApiError(
        isVideo
          ? '真实模式需要本地视频文件：请回到上传页重新选择 MP4 / MOV / M4V / WEBM 文件（示例录音仅用于 Mock 模式）。'
          : '真实模式需要本地音频文件：请回到上传页重新选择 MP3 / WAV / M4A / AAC / OGG / FLAC 文件（示例录音仅用于 Mock 模式）。',
        { status: 0, code: isVideo ? 'video_file_missing' : 'audio_file_missing' },
      ),
    )
  }
  const form = new FormData()
  form.append('file', raw)
  if (file) form.append('meta', JSON.stringify(file))
  form.append('hint', hint?.courseName ? `zh-CN:${hint.courseName}` : 'zh-CN')
  return request<AudioJobCreated>(isVideo ? '/asr/video' : '/asr', { method: 'POST', body: form })
}

type UploadedFileMetaArg = Parameters<NonNullable<ApocNoteAIService['submitAudioJob']>>[0]

/** 轮询器需要的 API 集合；真实模式下 useGeneration 直接使用这份实现 */
export const httpAudioJobApi: AudioJobApi = {
  submitAudioJob,
  getAudioJob(jobId) {
    return request<AudioJob>(`/jobs/${encodeURIComponent(jobId)}`)
  },
  getJobTranscript(jobId) {
    return request<TranscribeResult>(`/jobs/${encodeURIComponent(jobId)}/transcript`)
  },
  generateNote(req) {
    return httpAiService.generateNote(req)
  },
  updateNote(noteId, patch) {
    return request<ClassNote>(`/notes/${encodeURIComponent(noteId)}`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    })
  },
  getNote(noteId) {
    return request<ClassNote>(`/notes/${encodeURIComponent(noteId)}`)
  },
}

export const httpAiService: ApocNoteAIService = {
  /**
   * 兼容旧契约的便捷方法：提交音频任务 → 轮询到 ASR 成功 → 返回转写。
   * 第四阶段进度页不会调用它（进度页用 runAudioJob 展示真实阶段），
   * 保留是为了 ApocNoteAIService 接口完整，且确实走真实云端而不是示例数据。
   */
  async transcribe(file, onChunk, hint) {
    onChunk?.('正在提交转写任务…')
    const created = await submitAudioJob(file, hint)
    const { transcript } = await waitForTranscript(httpAudioJobApi, created.jobId, {
      onStatus: (job) => {
        if (job.status === 'transcribing') onChunk?.('Paraformer 正在识别音频…')
      },
      onRetry: (_err, attempt, max) => onChunk?.(`网络波动，正在重试（${attempt}/${max}）…`),
    })
    onChunk?.(transcript.text)
    return transcript
  },

  generateNote(req: GenerateNoteRequest): Promise<ClassNote> {
    return request<ClassNote>('/notes/generate', {
      method: 'POST',
      body: JSON.stringify(req),
    })
  },

  async generateQuestions(req: GenerateQuestionRequest): Promise<Question[]> {
    return request<Question[]>('/questions/generate', {
      method: 'POST',
      body: JSON.stringify(req),
    })
  },

  /**
   * 课堂题目自动整理。
   * 后端返回的 JSON 必须经过 normalizeClassQuestions 校验：
   * 字段越界、缺题干或缺时间戳的条目一律丢弃，避免模型编造的题进入笔记。
   */
  async extractClassQuestions(req: ExtractClassQuestionsRequest): Promise<ClassQuestion[]> {
    const raw = await request<unknown>('/questions/class', {
      method: 'POST',
      body: JSON.stringify({
        noteId: req.noteId,
        courseName: req.courseName,
        prompt: classQuestionPrompt(req),
        segments: req.transcript.segments,
      }),
    })
    return normalizeClassQuestions(raw)
  },

  submitAudioJob,
  getAudioJob(jobId) {
    return httpAudioJobApi.getAudioJob(jobId)
  },
  getJobTranscript(jobId) {
    return httpAudioJobApi.getJobTranscript(jobId)
  },
  updateNote(noteId: string, patch: NotePatchRequest) {
    return httpAudioJobApi.updateNote(noteId, patch)
  },
  getNote(noteId: string) {
    return httpAudioJobApi.getNote!(noteId)
  },
}
