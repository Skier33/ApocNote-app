import { describe, expect, it, vi } from 'vitest'
import {
  audioStatusToStage,
  jobStatusLabel,
  pollAudioJob,
  progressFromAudioJob,
  runAudioJob,
  type AudioJobApi,
} from './audioJobRunner'
import { ApiError } from './apiError'
import type {
  AudioJob,
  AudioJobStatus,
  ClassNote,
  ClassQuestion,
  PendingJob,
  TranscribeResult,
} from '../types'

/**
 * 第四阶段真实链路（不依赖 React / 真实云端）。
 *
 * 锁住四件事：
 * 1. 提交一次 → 轮询真实状态 → 取转写 → 生成笔记 → 从转录识别题目 → PATCH；
 * 2. 只有后端 completed 才算成功，PATCH 成功后面仍继续轮询确认；
 * 3. 刷新恢复（jobId / completed / extracting_questions）不重复生成；
 * 4. 失败、超时、取消、网络抖动重试都不会伪装成成功。
 */

const TRANSCRIPT: TranscribeResult = {
  text: '老师：今天我们讲导数。大家看这道题。',
  duration: 12.5,
  segments: [
    { start: 0, end: 3.5, speaker: 'speaker_1', text: '今天我们讲导数。' },
    { start: 3.5, end: 12.5, speaker: 'speaker_1', text: '大家看这道题。' },
  ],
}

const QUESTION: ClassQuestion = {
  question_id: 'cq_1',
  question_type: '计算题',
  question_source: '课堂例题',
  question_content: '求函数 f(x)=x² 的导数。',
  options: [],
  answer: '2x',
  solution: null,
  source_time: '00:00:03',
  source_start: 3,
  confidence: 'high',
  needs_review: false,
  evidence: '大家看这道题。',
}

function note(id = 'note_new', questions?: ClassQuestion[]): ClassNote {
  return {
    id,
    title: '导数与微分',
    courseId: 'course_1',
    courseName: '高等数学',
    chapterLabel: '第二章',
    lessonDate: '2026-11-27',
    style: 'standard',
    mode: 'detailed',
    summary: '本节课讲导数。',
    keywords: ['导数'],
    teacher: '张老师',
    audioDuration: 12.5,
    chapters: [],
    keyTakeaways: [],
    classQuestions: questions,
    createdAt: 1,
    updatedAt: 1,
  }
}

function audioJob(partial: Partial<AudioJob> & { status: AudioJobStatus }): AudioJob {
  return {
    jobId: 'asr_1',
    kind: 'asr_note',
    currentStage: 'upload',
    progress: null,
    stagePercent: null,
    originalFilename: '课堂.mp3',
    fileSize: 1024,
    fileType: 'audio/mpeg',
    errorCode: null,
    errorMessage: null,
    stageIndex: audioStatusToStage(partial.status),
    percent: null,
    logs: [],
    error: null,
    noteId: null,
    createdAt: 1,
    updatedAt: 1,
    ...partial,
  }
}

const JOB: PendingJob = {
  id: 'job_ui_1',
  courseName: '高等数学',
  style: 'standard',
  mode: 'detailed',
  file: { name: '课堂.mp3', size: 1024, type: 'audio/mpeg', kind: 'audio', duration: 12.5 },
  createdAt: 1,
}

function sequence(states: AudioJob[]) {
  let i = 0
  return vi.fn(async () => {
    const next = states[Math.min(i, states.length - 1)]
    i += 1
    return next
  })
}

function makeApi(overrides: Partial<AudioJobApi> = {}): AudioJobApi {
  return {
    submitAudioJob: vi.fn(async () => ({
      jobId: 'asr_1',
      status: 'uploaded' as const,
      message: '已接收',
    })),
    getAudioJob: vi.fn(async () => audioJob({ status: 'completed', progress: 100, stagePercent: 100 })),
    getJobTranscript: vi.fn(async () => TRANSCRIPT),
    generateNote: vi.fn(async () => note()),
    updateNote: vi.fn(async (_id: string, patch) =>
      note('note_new', patch.classQuestions),
    ),
    ...overrides,
  }
}

const noSleep = async () => {}

describe('真实任务完整链路', () => {
  it('提交 → 轮询 → 转写 → 生成笔记 → 识别题目 → PATCH → 确认 completed', async () => {
    const events: string[] = []
    const patched = note('note_new', [QUESTION])
    const getAudioJob = sequence([
      audioJob({ status: 'uploading_to_oss' }),
      audioJob({ status: 'transcribing' }),
      audioJob({ status: 'generating_note' }),
      audioJob({ status: 'extracting_questions' }),
      audioJob({ status: 'completed', progress: 100, stagePercent: 100 }),
    ])
    const api = makeApi({
      getAudioJob,
      updateNote: vi.fn(async () => {
        events.push('patch')
        return patched
      }),
    })
    const onStatus = vi.fn((job: AudioJob) => events.push(`status:${job.status}`))
    const extract = vi.fn(() => [QUESTION])
    const onJobId = vi.fn()

    const result = await runAudioJob({
      job: JOB,
      api,
      onStatus,
      onJobId,
      extractQuestions: extract,
      sleep: noSleep,
    })

    expect(result).toBe(patched)
    expect(api.submitAudioJob).toHaveBeenCalledTimes(1)
    expect(onJobId).toHaveBeenCalledWith('asr_1')
    expect(api.getJobTranscript).toHaveBeenCalledWith('asr_1')
    expect(api.generateNote).toHaveBeenCalledWith(
      expect.objectContaining({
        courseName: '高等数学',
        transcript: TRANSCRIPT,
        jobId: 'asr_1',
      }),
    )
    expect(extract).toHaveBeenCalledWith(TRANSCRIPT)
    expect(api.updateNote).toHaveBeenCalledWith('note_new', {
      classQuestions: [QUESTION],
      jobId: 'asr_1',
    })

    const statuses = onStatus.mock.calls.map((call) => call[0].status as AudioJobStatus)
    expect(statuses[0]).toBe('uploading_to_oss')
    // completed 只能出现在 PATCH 之后，且是最后一个状态
    expect(events.indexOf('patch')).toBeLessThan(events.lastIndexOf('status:completed'))
    expect(statuses[statuses.length - 1]).toBe('completed')
  })

  it('ASR 没有任何片段也照实保存空数组，不伪造题目', async () => {
    const emptyTranscript: TranscribeResult = { text: '（空白转录）', duration: 3, segments: [] }
    const api = makeApi({
      getAudioJob: sequence([
        audioJob({ status: 'generating_note' }),
        audioJob({ status: 'completed', progress: 100 }),
      ]),
      getJobTranscript: vi.fn(async () => emptyTranscript),
      generateNote: vi.fn(async () => note('note_empty')),
      updateNote: vi.fn(async () => note('note_empty', [])),
    })
    const extract = vi.fn(() => [])

    await runAudioJob({ job: JOB, api, extractQuestions: extract, sleep: noSleep })

    expect(api.updateNote).toHaveBeenCalledWith('note_empty', {
      classQuestions: [],
      jobId: 'asr_1',
    })
  })

  it('PATCH 后任务还没 completed 时继续轮询，绝不提前返回成功', async () => {
    const getAudioJob = sequence([
      audioJob({ status: 'generating_note' }),
      audioJob({ status: 'extracting_questions' }),
      audioJob({ status: 'extracting_questions' }),
      audioJob({ status: 'completed', progress: 100, stagePercent: 100 }),
    ])
    const api = makeApi({ getAudioJob })
    const onStatus = vi.fn()

    await runAudioJob({
      job: JOB,
      api,
      onStatus,
      extractQuestions: () => [],
      sleep: noSleep,
    })

    expect(getAudioJob).toHaveBeenCalledTimes(4)
    expect(onStatus.mock.calls.at(-1)?.[0].status).toBe('completed')
  })
})

describe('刷新恢复与幂等', () => {
  it('已有 jobId 时不再提交新任务', async () => {
    const api = makeApi({
      getAudioJob: sequence([
        audioJob({ status: 'generating_note' }),
        audioJob({ status: 'completed', progress: 100 }),
      ]),
    })

    await runAudioJob({
      job: { ...JOB, jobId: 'asr_existing' },
      api,
      extractQuestions: () => [],
      sleep: noSleep,
    })

    expect(api.submitAudioJob).not.toHaveBeenCalled()
    expect(api.getAudioJob).toHaveBeenCalledWith('asr_existing')
  })

  it('已完成任务：读回本地笔记，不重复生成 / 不重复 PATCH', async () => {
    const existing = note('note_done', [QUESTION])
    const api = makeApi({
      getAudioJob: vi.fn(async () =>
        audioJob({ status: 'completed', progress: 100, noteId: 'note_done' }),
      ),
    })
    const recoverNote = vi.fn(() => existing)
    const onNote = vi.fn()

    const result = await runAudioJob({
      job: { ...JOB, jobId: 'asr_done' },
      api,
      recoverNote,
      onNote,
      extractQuestions: () => [QUESTION],
      sleep: noSleep,
    })

    expect(result).toBe(existing)
    expect(recoverNote).toHaveBeenCalledWith('note_done')
    expect(api.generateNote).not.toHaveBeenCalled()
    expect(api.updateNote).not.toHaveBeenCalled()
    expect(onNote).toHaveBeenCalledWith(existing)
  })

  it('已生成笔记、停在 extracting_questions：继续识别题目而不是重新生成笔记', async () => {
    const existing = note('note_partial')
    const patched = note('note_partial', [QUESTION])
    const api = makeApi({
      getAudioJob: sequence([
        audioJob({ status: 'extracting_questions', noteId: 'note_partial' }),
        audioJob({ status: 'completed', progress: 100, noteId: 'note_partial' }),
      ]),
      getNote: vi.fn(async () => existing),
      updateNote: vi.fn(async () => patched),
    })

    const result = await runAudioJob({
      job: { ...JOB, jobId: 'asr_partial' },
      api,
      extractQuestions: () => [QUESTION],
      sleep: noSleep,
    })

    expect(api.generateNote).not.toHaveBeenCalled()
    expect(api.getNote).toHaveBeenCalledWith('note_partial')
    expect(api.updateNote).toHaveBeenCalledWith('note_partial', {
      classQuestions: [QUESTION],
      jobId: 'asr_partial',
    })
    expect(result).toBe(patched)
  })
})

describe('失败 / 超时 / 网络抖动 / 取消', () => {
  it('后端 failed：保留错误码与原因，不生成笔记', async () => {
    const api = makeApi({
      getAudioJob: sequence([
        audioJob({ status: 'transcribing' }),
        audioJob({
          status: 'failed',
          errorCode: 'asr_task_failed',
          errorMessage: 'Paraformer 识别失败（音频损坏）',
        }),
      ]),
    })

    const promise = runAudioJob({ job: JOB, api, sleep: noSleep })
    await expect(promise).rejects.toMatchObject({
      name: 'ApiError',
      code: 'asr_task_failed',
    })
    await expect(promise).rejects.toThrow('Paraformer 识别失败（音频损坏）')
    expect(api.generateNote).not.toHaveBeenCalled()
  })

  it('轮询网络错误自动重试，恢复后继续', async () => {
    let calls = 0
    const getAudioJob = vi.fn(async () => {
      calls += 1
      if (calls === 1) throw new ApiError('Failed to fetch', { status: 0, code: 'network_error' })
      return audioJob({ status: 'completed', progress: 100 })
    })
    const retries: number[] = []

    const result = await pollAudioJob({ getAudioJob }, 'asr_1', (s) => s === 'completed', {
      sleep: noSleep,
      onRetry: (_err, attempt) => retries.push(attempt),
    })

    expect(result.status).toBe('completed')
    expect(retries).toEqual([1])
    expect(getAudioJob).toHaveBeenCalledTimes(2)
  })

  it('网络错误连续 4 次后如实失败，不伪装成功', async () => {
    const getAudioJob = vi.fn(async () => {
      throw new ApiError('Failed to fetch', { status: 0, code: 'network_error' })
    })

    await expect(
      pollAudioJob({ getAudioJob }, 'asr_1', (s) => s === 'completed', { sleep: noSleep }),
    ).rejects.toMatchObject({ code: 'network_error' })
    expect(getAudioJob).toHaveBeenCalledTimes(4)
  })

  it('等待超时：明确提示任务可能仍在后台，且不当作成功', async () => {
    let clock = 0
    const getAudioJob = vi.fn(async () => {
      clock += 10_000
      return audioJob({ status: 'transcribing' })
    })

    await expect(
      pollAudioJob({ getAudioJob }, 'asr_1', (s) => s === 'completed', {
        sleep: noSleep,
        now: () => clock,
        timeoutMs: 5_000,
      }),
    ).rejects.toMatchObject({ code: 'job_timeout' })
    expect(getAudioJob).toHaveBeenCalledTimes(1)
  })

  it('取消（AbortSignal）：立即停止轮询并抛 AbortError', async () => {
    const controller = new AbortController()
    const getAudioJob = vi.fn(async () => audioJob({ status: 'transcribing' }))

    const promise = pollAudioJob({ getAudioJob }, 'asr_1', (s) => s === 'completed', {
      signal: controller.signal,
      timeoutMs: 60_000,
      sleep: async () => controller.abort(),
    })

    await expect(promise).rejects.toMatchObject({ name: 'AbortError' })
    expect(getAudioJob).toHaveBeenCalledTimes(1)
  })
})

describe('真实进度映射：不编造百分比', () => {
  it('后端 progress=null 时标记 indeterminate，percent 保持 0', () => {
    expect(
      progressFromAudioJob(audioJob({ status: 'transcribing', progress: null, stagePercent: null })),
    ).toEqual({
      stageIndex: 1,
      percent: 0,
      stagePercent: 0,
      indeterminate: true,
    })
  })

  it('后端给出精确百分比时原样透传', () => {
    expect(
      progressFromAudioJob(
        audioJob({ status: 'transcribing', progress: 37, stagePercent: 50 }),
      ),
    ).toEqual({
      stageIndex: 1,
      percent: 37,
      stagePercent: 50,
      indeterminate: false,
    })
  })

  it('completed 统一为 100（完成是确定状态）', () => {
    expect(
      progressFromAudioJob(audioJob({ status: 'completed', progress: 100, stagePercent: 100 })),
    ).toEqual({
      stageIndex: 4,
      percent: 100,
      stagePercent: 100,
      indeterminate: false,
    })
  })

  it('9 个后端状态映射到 5 个前端阶段', () => {
    expect(audioStatusToStage('uploaded')).toBe(0)
    expect(audioStatusToStage('extracting_audio')).toBe(0)
    expect(audioStatusToStage('uploading_to_oss')).toBe(0)
    expect(audioStatusToStage('submitting_asr')).toBe(1)
    expect(audioStatusToStage('transcribing')).toBe(1)
    expect(audioStatusToStage('generating_note')).toBe(2)
    expect(audioStatusToStage('extracting_questions')).toBe(3)
    expect(audioStatusToStage('completed')).toBe(4)
    expect(audioStatusToStage('failed')).toBe(0)
  })

  it('真实进度页对 9 个后端状态都有明确中文标签', () => {
    expect(jobStatusLabel('uploaded')).toBe('音频上传中')
    expect(jobStatusLabel('extracting_audio')).toBe('视频音轨提取中')
    expect(jobStatusLabel('uploading_to_oss')).toBe('音频上传中')
    expect(jobStatusLabel('submitting_asr')).toBe('语音识别中')
    expect(jobStatusLabel('transcribing')).toBe('语音识别中')
    expect(jobStatusLabel('generating_note')).toBe('AI 整理笔记中')
    expect(jobStatusLabel('extracting_questions')).toBe('课堂题目提取中')
    expect(jobStatusLabel('completed')).toBe('任务完成')
    expect(jobStatusLabel('failed')).toBe('任务失败')
  })
})

describe('视频任务：提取音轨阶段如实展示', () => {
  it('视频提交提示与 FFmpeg 阶段日志都使用视频措辞', async () => {
    const videoJob: PendingJob = {
      ...JOB,
      file: { name: '课堂.mp4', size: 2048, type: 'video/mp4', kind: 'video', duration: 12.5 },
    }
    const api = makeApi({
      getAudioJob: sequence([
        audioJob({ status: 'extracting_audio' }),
        audioJob({ status: 'generating_note' }),
        audioJob({ status: 'completed', progress: 100 }),
      ]),
    })
    const logs: string[] = []

    await runAudioJob({
      job: videoJob,
      api,
      extractQuestions: () => [],
      onLog: (line) => logs.push(line),
      sleep: noSleep,
    })

    expect(logs[0]).toContain('正在提交视频任务')
    expect(logs.some((line) => line.includes('FFmpeg 提取视频音轨'))).toBe(true)
    // 视频任务同样走完整 ASR / 笔记 / 题目链路
    expect(api.getJobTranscript).toHaveBeenCalledWith('asr_1')
    expect(api.generateNote).toHaveBeenCalled()
  })
})