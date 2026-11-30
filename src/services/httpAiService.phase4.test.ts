import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { httpAiService } from './httpAiService'
import { rememberRawFile } from './fileService'
import type { AudioJob, ClassQuestion, UploadedFileMeta } from '../types'

/**
 * 第四阶段 HTTP 契约：
 *   POST /asr 是 multipart 快速响应（jobId），不是同步转写结果；
 *   GET /jobs/{id} 与 /jobs/{id}/transcript 使用真实任务号；
 *   PATCH /notes/{id} 必须能把 classQuestions + jobId 回存，驱动任务链完成。
 */

const BASE = 'http://backend.test/api/v1'
const TOKEN = 'sk-FRONTEND-TEST-TOKEN-MUST-NOT-LEAK'

const META: UploadedFileMeta = {
  name: '课堂.mp3',
  size: 1024,
  type: 'audio/mpeg',
  kind: 'audio',
  duration: 12.5,
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function lastCall(fetchMock: ReturnType<typeof vi.fn>): [string, RequestInit] {
  const call = fetchMock.mock.calls.at(-1)
  if (!call) throw new Error('fetch 未被调用')
  return call as [string, RequestInit]
}

const QUESTION: ClassQuestion = {
  question_id: 'cq_1',
  question_type: '计算题',
  question_source: '课堂例题',
  question_content: '求 f(x)=x² 的导数。',
  options: [],
  answer: '2x',
  solution: null,
  source_time: '00:00:03',
  source_start: 3,
  confidence: 'high',
  needs_review: false,
  evidence: '大家看这道题。',
}

const JOB: AudioJob = {
  jobId: 'asr_1',
  kind: 'asr_note',
  status: 'transcribing',
  currentStage: 'asr',
  progress: null,
  stagePercent: null,
  originalFilename: '课堂.mp3',
  fileSize: 1024,
  fileType: 'audio/mpeg',
  errorCode: null,
  errorMessage: null,
  stageIndex: 1,
  percent: null,
  logs: [],
  error: null,
  noteId: null,
  createdAt: 1,
  updatedAt: 1,
}

beforeEach(() => {
  vi.stubEnv('VITE_API_BASE', BASE)
  vi.stubEnv('VITE_API_TOKEN', TOKEN)
  rememberRawFile(new File([new Uint8Array(8)], '课堂.mp3', { type: 'audio/mpeg' }))
})

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  rememberRawFile(null)
})

describe('POST /asr：multipart 快速返回 jobId', () => {
  it('带上真实文件、meta 与 hint，解析 { jobId, status, message }', async () => {
    const fetchMock = vi.fn(async () =>
      json({ jobId: 'asr_1', status: 'uploaded', message: '已接收《课堂.mp3》' }, 202),
    )
    vi.stubGlobal('fetch', fetchMock)

    const created = await httpAiService.submitAudioJob!(META, { courseName: '高等数学' })

    expect(created).toEqual({
      jobId: 'asr_1',
      status: 'uploaded',
      message: '已接收《课堂.mp3》',
    })
    const [url, init] = lastCall(fetchMock)
    expect(url).toBe(`${BASE}/asr`)
    expect(init.method).toBe('POST')
    const form = init.body as FormData
    expect(form).toBeInstanceOf(FormData)
    const uploaded = form.get('file') as File
    expect(uploaded.name).toBe('课堂.mp3')
    expect(JSON.parse(String(form.get('meta')))).toEqual(META)
    expect(form.get('hint')).toBe('zh-CN:高等数学')
    const headers = init.headers as Headers
    expect(headers.get('Authorization')).toBe(`Bearer ${TOKEN}`)
    // FormData 由浏览器自动带 boundary，不能手写 Content-Type
    expect(headers.get('Content-Type')).toBeNull()
  })

  it('没有本地文件时明确报 audio_file_missing，且不发请求', async () => {
    rememberRawFile(null)
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)

    const err = await httpAiService.submitAudioJob!(META).catch((e: unknown) => e)

    expect(err).toMatchObject({ name: 'ApiError', code: 'audio_file_missing' })
    expect((err as Error).message).toContain('真实模式需要本地音频文件')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('视频文件提交到 /asr/video，而不是音频接口', async () => {
    rememberRawFile(new File([new Uint8Array(8)], '课堂.mp4', { type: 'video/mp4' }))
    const videoMeta: UploadedFileMeta = {
      name: '课堂.mp4',
      size: 2048,
      type: 'video/mp4',
      kind: 'video',
      duration: 12.5,
    }
    const fetchMock = vi.fn(async () =>
      json({ jobId: 'asr_v1', status: 'uploaded', message: '已接收《课堂.mp4》' }, 202),
    )
    vi.stubGlobal('fetch', fetchMock)

    const created = await httpAiService.submitAudioJob!(videoMeta, { courseName: '高等数学' })

    expect(created.jobId).toBe('asr_v1')
    const [url, init] = lastCall(fetchMock)
    expect(url).toBe(`${BASE}/asr/video`)
    const form = init.body as FormData
    expect((form.get('file') as File).name).toBe('课堂.mp4')
    expect(JSON.parse(String(form.get('meta')))).toEqual(videoMeta)
  })

  it('视频没有本地文件时报 video_file_missing，区分音频错误', async () => {
    rememberRawFile(null)
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    const videoMeta: UploadedFileMeta = {
      name: '课堂.mp4',
      size: 2048,
      type: 'video/mp4',
      kind: 'video',
      duration: 12.5,
    }

    const err = await httpAiService.submitAudioJob!(videoMeta).catch((e: unknown) => e)

    expect(err).toMatchObject({ name: 'ApiError', code: 'video_file_missing' })
    expect((err as Error).message).toContain('真实模式需要本地视频文件')
    expect(fetchMock).not.toHaveBeenCalled()
  })
})

describe('GET /jobs 与 transcript', () => {
  it('按 jobId 查询真实任务（编码路径参数）', async () => {
    const fetchMock = vi.fn(async () => json(JOB))
    vi.stubGlobal('fetch', fetchMock)

    const job = await httpAiService.getAudioJob!('asr/1')

    expect(job).toEqual(JOB)
    const [url, init] = lastCall(fetchMock)
    expect(url).toBe(`${BASE}/jobs/asr%2F1`)
    expect(init.method).toBeUndefined() // 默认 GET
  })

  it('ASR 成功后返回 TranscribeResult 原样结构', async () => {
    const transcript = {
      text: '今天我们讲导数。',
      duration: 12.5,
      segments: [{ start: 0, end: 3.5, speaker: 'speaker_1', text: '今天我们讲导数。' }],
    }
    const fetchMock = vi.fn(async () => json(transcript))
    vi.stubGlobal('fetch', fetchMock)

    await expect(httpAiService.getJobTranscript!('asr_1')).resolves.toEqual(transcript)
    expect(lastCall(fetchMock)[0]).toBe(`${BASE}/jobs/asr_1/transcript`)
  })

  it('未完成 / 失败时后端 409 的原因原样透出', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        json(
          {
            error: {
              code: 'transcript_not_ready',
              message: '任务尚未完成转写（当前 transcribing）',
              path: '/api/v1/jobs/asr_1/transcript',
            },
          },
          409,
        ),
      ),
    )

    const err = await httpAiService.getJobTranscript!('asr_1').catch((e: unknown) => e)
    expect(err).toMatchObject({ name: 'ApiError', code: 'transcript_not_ready', status: 409 })
  })
})

describe('PATCH /notes/{id}：课堂题目与任务号', () => {
  it('classQuestions 按既有 snake_case 契约提交，并带上 jobId', async () => {
    const saved = { id: 'note_1', title: '导数', classQuestions: [QUESTION] }
    const fetchMock = vi.fn(async () => json(saved))
    vi.stubGlobal('fetch', fetchMock)

    const result = await httpAiService.updateNote!('note_1', {
      classQuestions: [QUESTION],
      jobId: 'asr_1',
    })

    expect(result).toEqual(saved)
    const [url, init] = lastCall(fetchMock)
    expect(url).toBe(`${BASE}/notes/note_1`)
    expect(init.method).toBe('PATCH')
    const body = JSON.parse(String(init.body))
    expect(body).toEqual({ classQuestions: [QUESTION], jobId: 'asr_1' })
    expect(body.classQuestions[0].question_id).toBe('cq_1')
    const headers = init.headers as Headers
    expect(headers.get('Content-Type')).toBe('application/json')
  })

  it('空数组也照实提交（表示真实转录中确实没有题目）', async () => {
    const fetchMock = vi.fn(async () => json({ id: 'note_1' }))
    vi.stubGlobal('fetch', fetchMock)

    await httpAiService.updateNote!('note_1', { classQuestions: [], jobId: 'asr_1' })

    expect(JSON.parse(String(lastCall(fetchMock)[1].body))).toEqual({
      classQuestions: [],
      jobId: 'asr_1',
    })
  })
})

describe('刷新恢复', () => {
  it('GET /notes/{id} 读取已经落库的笔记', async () => {
    const note = { id: 'note_1', title: '导数' }
    const fetchMock = vi.fn(async () => json(note))
    vi.stubGlobal('fetch', fetchMock)

    await expect(httpAiService.getNote!('note_1')).resolves.toEqual(note)
    expect(lastCall(fetchMock)[0]).toBe(`${BASE}/notes/note_1`)
  })
})