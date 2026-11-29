import { useCallback, useEffect, useRef, useState } from 'react'
import { generationStages, stageDurations } from '../data/options'
import { aiService, usingMockApi } from '../services/aiService'
import { ApiError } from '../services/apiError'
import { progressFromAudioJob, runAudioJob } from '../services/audioJobRunner'
import { httpAudioJobApi } from '../services/httpAiService'
import { storage } from '../services/storageService'
import type {
  AudioJob,
  ClassNote,
  GenerationProgress,
  PendingJob,
  TranscribeResult,
} from '../types'
import { sleep } from '../utils/id'
import { styleName } from '../utils/noteStyle'

const TICK = 60

const INITIAL: GenerationProgress = {
  status: 'idle',
  stageIndex: 0,
  percent: 0,
  stagePercent: 0,
  indeterminate: false,
  logs: [],
}

export interface UseGeneration {
  progress: GenerationProgress
  /** 转写阶段的实时文字流，用于让进度页「有内容在动」 */
  transcript: string
  note: ClassNote | null
  run: (job: PendingJob) => Promise<ClassNote | null>
  cancel: () => void
  reset: () => void
}

/**
 * 生成进度引擎。
 *
 * 用「任务代号」epoch 管生命周期：每次启动 / 取消 / 卸载都会推进代号，
 * 还在跑的旧循环发现自己过期就立即停下，因此 StrictMode 的双绑定、
 * 用户点取消、以及连点「重新生成」都不会互相污染。
 *
 * 两种模式完全分离：
 * - Mock（默认）：保留第一阶段的阶段动画与模拟转写，离线即可完整演示；
 * - 真实：提交 POST /asr 拿 jobId，每 2.5 秒轮询 GET /jobs/{id}，
 *   只显示后端真实状态；没有精确百分比时标记 indeterminate，绝不编数字。
 */
export function useGeneration(): UseGeneration {
  const [progress, setProgress] = useState<GenerationProgress>(INITIAL)
  const [transcript, setTranscript] = useState('')
  const [note, setNote] = useState<ClassNote | null>(null)
  const epoch = useRef(0)
  const abortRef = useRef<AbortController | null>(null)

  /**
   * 卸载时推进代号，让本次组件的循环停下来。
   * StrictMode 会在挂载后立刻「模拟卸载」再重挂，此时组件其实还活着，
   * 所以只认真正完成过一次宏任务的卸载 —— 模拟卸载时定时器还没触发，直接忽略。
   */
  const settled = useRef(false)
  useEffect(() => {
    settled.current = false
    const timer = window.setTimeout(() => {
      settled.current = true
    }, 0)
    return () => {
      window.clearTimeout(timer)
      if (settled.current) {
        epoch.current += 1
        abortRef.current?.abort()
      }
      settled.current = false
    }
  }, [])

  const cancel = useCallback(() => {
    abortRef.current?.abort()
    epoch.current += 1
    setProgress((p) => {
      if (p.status !== 'running') return p
      return {
        ...p,
        status: 'idle',
        stagePercent: 0,
        indeterminate: false,
        cancelled: true,
        logs: [
          ...p.logs,
          usingMockApi
            ? '已取消本地模拟任务。'
            : '已停止本地轮询。服务器没有取消接口，云端任务仍会继续；可点击「继续查看」恢复进度。',
        ],
      }
    })
  }, [])

  const reset = useCallback(() => {
    abortRef.current?.abort()
    epoch.current += 1
    setProgress(INITIAL)
    setTranscript('')
    setNote(null)
  }, [])

  /* ------------------------------------------------------------------ */
  /* Mock 模式：与第一阶段完全一致（假进度仅存在于 Mock）                */
  /* ------------------------------------------------------------------ */

  const runMock = useCallback(async (job: PendingJob) => {
    const my = (epoch.current += 1)
    const alive = () => epoch.current === my
    const abort = (): never => {
      throw new DOMException('已取消', 'AbortError')
    }
    const patch = (next: Partial<GenerationProgress>) => {
      if (alive()) setProgress((p) => ({ ...p, ...next }))
    }
    const log = (line: string) => {
      if (alive()) setProgress((p) => ({ ...p, logs: [...p.logs, line] }))
    }

    setNote(null)
    setTranscript('')
    patch({ ...INITIAL, status: 'running' })
    log(`已接收任务：${job.file?.name ?? '示例课堂录音'}`)

    /** 阶段动画：仅 Mock 模式使用，按预设耗时推进百分比 */
    const animate = async (index: number) => {
      const total = stageDurations[generationStages[index].id]
      let elapsed = 0
      while (elapsed < total) {
        if (!alive()) abort()
        await sleep(TICK)
        elapsed += TICK
        const stagePercent = Math.min(100, ((elapsed + TICK) / total) * 100)
        patch({
          stageIndex: index,
          stagePercent,
          percent: Math.min(100, ((index + stagePercent / 100) / generationStages.length) * 100),
        })
      }
    }

    let generated: ClassNote | null = null
    /** 转写结果要留给课堂题目识别当唯一依据 */
    let asr: TranscribeResult | null = null

    try {
      for (let i = 0; i < generationStages.length; i += 1) {
        if (!alive()) abort()
        const stage = generationStages[i]
        patch({ stageIndex: i, stagePercent: 0 })

        let workError: unknown = null
        const work = (async () => {
          switch (stage.id) {
            case 'upload':
              log(
                `校验文件格式${job.file ? `（${job.file.kind === 'video' ? '视频' : '音频'}，${Math.max(1, Math.round(job.file.size / 1024 / 1024))} MB）` : ''}`,
              )
              break
            case 'transcribe': {
              const res = await aiService.transcribe(
                job.file,
                (preview) => {
                  if (alive()) setTranscript(preview)
                },
                { courseName: job.courseName },
              )
              asr = res
              log(`转写完成，共 ${res.text.length} 字 / ${res.segments.length} 个语音片段`)
              break
            }
            case 'analyze':
              log('识别到定义、公式、例题与易错点，并建立知识点关联')
              break
            case 'compose': {
              generated = await aiService.generateNote({
                courseName: job.courseName,
                chapterLabel: job.chapterLabel,
                style: job.style,
                mode: job.mode,
                file: job.file ?? undefined,
                transcript: asr,
              })
              const saved = generated as ClassNote | null
              if (saved && alive()) {
                storage.upsertNote(saved)
                setNote(saved)
                log(`按「${styleName(saved.style)}」风格排版生成 ${saved.chapters.length} 个章节`)
                // 笔记生成完成后，再单独跑一次课堂题目整理
                const found = saved.classQuestions?.length ?? 0
                const review = saved.classQuestions?.filter((q) => q.needs_review).length ?? 0
                log(
                  found
                    ? `转录中识别到 ${found} 道课堂题目${review ? `，其中 ${review} 道建议核对原声` : ''}`
                    : '转录中未识别到课堂题目，本份笔记不添加题目模块',
                )
              }
              break
            }
            case 'done':
              log('已保存到「我的笔记」')
              break
          }
        })().catch((err: unknown) => {
          workError = err
        })

        // 阶段动画与实际任务并行；任务失败时在该阶段结束后抛出
        await Promise.all([animate(i), work])
        if (workError) throw workError
        if (!alive()) abort()
        patch({ stagePercent: 100 })
      }

      patch({
        status: 'success',
        percent: 100,
        stagePercent: 100,
        stageIndex: generationStages.length - 1,
        indeterminate: false,
      })
      return generated
    } catch (err) {
      if (!alive() || (err as Error)?.name === 'AbortError') return null
      const message = (err as Error)?.message ?? '未知错误'
      patch({ status: 'error', error: message, indeterminate: false })
      log(`生成失败：${message}`)
      return null
    }
  }, [])

  /* ------------------------------------------------------------------ */
  /* 真实模式：jobId + 轮询，状态与百分比全部来自后端                    */
  /* ------------------------------------------------------------------ */

  const runReal = useCallback(async (job: PendingJob) => {
    const my = (epoch.current += 1)
    const alive = () => epoch.current === my
    const patch = (next: Partial<GenerationProgress>) => {
      if (alive()) setProgress((p) => ({ ...p, ...next }))
    }
    const log = (line: string) => {
      if (alive()) setProgress((p) => ({ ...p, logs: [...p.logs, line] }))
    }

    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller

    // 刷新恢复：LocalStorage 里可能已经保存了同一任务的 jobId
    const stored = storage.getJob()
    const resumed: PendingJob =
      !job.jobId && stored && stored.id === job.id && stored.jobId
        ? { ...job, jobId: stored.jobId }
        : job

    setNote(null)
    setTranscript('')
    patch({ ...INITIAL, status: 'running', cancelled: false })
    log(`真实模式：${job.file?.name ?? '未知音频'}（${job.courseName}）`)

    const applyStatus = (snapshot: AudioJob) => {
      if (!alive()) return
      const view = progressFromAudioJob(snapshot)
      patch({
        status: snapshot.status === 'completed' ? 'success' : 'running',
        stageIndex: view.stageIndex,
        // 后端 progress 为 null 表示没有精确百分比：界面必须显示不确定进度
        percent: view.percent,
        stagePercent: view.stagePercent,
        indeterminate: view.indeterminate,
        jobId: snapshot.jobId,
        jobStatus: snapshot.status,
      })
    }

    try {
      const result = await runAudioJob({
        job: resumed,
        api: httpAudioJobApi,
        signal: controller.signal,
        onLog: log,
        onStatus: applyStatus,
        onRetry: (err, attempt, max) => {
          const reason = err instanceof ApiError ? err.message : '网络错误'
          log(`网络波动，正在重试（${attempt}/${max}）：${reason}`)
        },
        onJobId: (jobId) => {
          const current = storage.getJob()
          const base = current && current.id === job.id ? current : job
          storage.saveJob({ ...base, jobId })
          patch({ jobId })
        },
        onTranscript: (res) => {
          if (alive()) setTranscript(res.text)
        },
        onNote: (saved) => {
          if (!alive()) return
          storage.upsertNote(saved)
          setNote(saved)
        },
        recoverNote: (noteId) => storage.getNote(noteId) ?? null,
      })

      if (!alive()) return null
      if (result) {
        storage.upsertNote(result)
        setNote(result)
      }
      patch({
        status: 'success',
        stageIndex: generationStages.length - 1,
        percent: 100,
        stagePercent: 100,
        indeterminate: false,
      })
      log('已保存到「我的笔记」')
      return result
    } catch (err) {
      if (!alive() || (err as Error)?.name === 'AbortError') return null
      const message = (err as Error)?.message ?? '未知错误'
      const code = err instanceof ApiError ? err.code : undefined
      patch({ status: 'error', error: message, errorCode: code, indeterminate: false })
      log(`生成失败：${message}`)
      return null
    } finally {
      if (abortRef.current === controller) abortRef.current = null
    }
  }, [])

  const run = useCallback(
    (job: PendingJob) => (usingMockApi ? runMock(job) : runReal(job)),
    [runMock, runReal],
  )

  return { progress, transcript, note, run, cancel, reset }
}