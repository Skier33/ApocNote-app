import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  Check,
  FileAudio,
  FileVideo,
  Info,
  Loader2,
  RotateCcw,
  Sparkles,
  X,
} from 'lucide-react'
import { generationStages } from '../data/options'
import { NoteToc } from '../components/reader/NoteToc'
import { Button, ButtonLink } from '../components/ui/Button'
import { Card, SectionHeading } from '../components/ui/Card'
import { ProgressBar, ProgressRing } from '../components/ui/Progress'
import { useGeneration } from '../hooks/useGeneration'
import { useToast } from '../hooks/useToast'
import { usingMockApi } from '../services/aiService'
import { jobStatusLabel } from '../services/audioJobRunner'
import { storage } from '../services/storageService'
import { styleThemes } from '../utils/noteStyle'
import { buildOutline } from '../utils/note'
import { formatBytes, formatMinutes } from '../utils/format'
import { cn } from '../utils/cn'

export function ProgressPage() {
  const navigate = useNavigate()
  const toast = useToast()
  const job = useMemo(() => storage.getJob(), [])
  const { progress, transcript, note, run, cancel } = useGeneration()
  const started = useRef(false)
  const [logVisible, setLogVisible] = useState(true)
  const logRef = useRef<HTMLDivElement>(null)
  const real = !usingMockApi
  const isVideo = job?.file?.kind === 'video'
  const mediaLabel = isVideo ? '视频' : '音频'
  const jobId = progress.jobId ?? job?.jobId

  // 进入页面即开始生成；StrictMode 下只跑一次
  useEffect(() => {
    if (!job || started.current) return
    started.current = true
    void run(job)
  }, [job, run])

  // 生成成功后自动打开完整笔记
  useEffect(() => {
    if (progress.status !== 'success' || !note) return
    const t = setTimeout(() => navigate(`/notes/${note.id}`), 1400)
    return () => clearTimeout(t)
  }, [progress.status, note, navigate])

  useEffect(() => {
    if (progress.status === 'error') toast.push(progress.error ?? '生成失败', 'error')
  }, [progress.status, progress.error, toast])

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight })
  }, [progress.logs, transcript])

  const outline = useMemo(() => (note ? buildOutline(note) : []), [note])

  if (!job) {
    return (
      <div className="mx-auto max-w-2xl px-4 py-16 text-center sm:px-6">
        <span className="mx-auto grid size-12 place-items-center rounded-xl bg-ink-100 text-ink-400">
          <Info size={22} />
        </span>
        <h1 className="mt-4 text-[20px] font-semibold text-ink-900">没有正在进行的任务</h1>
        <p className="mt-2 text-[13.5px] text-ink-500">
          先上传一段课堂录音或视频，再回到这里查看生成进度。
        </p>
        <ButtonLink to="/upload" className="mt-5" icon={<ArrowRight size={16} />}>
          去上传课堂
        </ButtonLink>
      </div>
    )
  }

  const overall = Math.round(progress.percent)
  const indeterminate = progress.status === 'running' && progress.indeterminate === true
  const cancelled = progress.status === 'idle' && progress.cancelled === true
  const canResume =
    real &&
    Boolean(jobId) &&
    (cancelled || progress.errorCode === 'job_timeout' || progress.errorCode === 'network_error')

  /** 真实模式直接展示后端状态；Mock 模式仍按阶段名展示 */
  const currentStatus =
    progress.status === 'success'
      ? '任务完成'
      : progress.status === 'error'
        ? '任务失败'
        : cancelled
          ? '已停止本地轮询'
          : real && progress.jobStatus
            ? jobStatusLabel(progress.jobStatus)
            : generationStages[progress.stageIndex]?.label

  return (
    <div className="mx-auto max-w-[1180px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-ink-900 sm:text-[26px]">
            {real ? `正在处理课堂${mediaLabel}` : '正在生成学习笔记'}
          </h1>
          <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-ink-500">
            {isVideo ? (
              <FileVideo size={14} className="text-brand-600" />
            ) : (
              <FileAudio size={14} className="text-brand-600" />
            )}
            <span className="font-medium text-ink-700">{job.file?.name}</span>
            <span className="text-ink-300">·</span>
            <span>{formatBytes(job.file?.size ?? 0)}</span>
            <span className="text-ink-300">·</span>
            <span>{formatMinutes(job.file?.duration ?? 0)}</span>
            <span className="text-ink-300">·</span>
            <span>{job.courseName}</span>
            <span
              className={cn(
                'rounded-full px-2 py-0.5 text-[11px] font-medium',
                real ? 'bg-emerald-50 text-emerald-700' : 'bg-ink-100 text-ink-500',
              )}
            >
              {real ? '真实云端任务' : 'Mock 演示'}
            </span>
            {real && progress.status === 'running' && progress.jobStatus ? (
              <span className="rounded-full bg-brand-50 px-2 py-0.5 text-[11px] font-medium text-brand-700">
                {jobStatusLabel(progress.jobStatus)}
              </span>
            ) : null}
          </p>
          {jobId ? (
            <p className="mt-1.5 font-mono text-[11.5px] text-ink-400">任务号 {jobId}</p>
          ) : null}
        </div>
        {progress.status === 'running' ? (
          <Button variant="ghost" size="sm" icon={<X size={15} />} onClick={cancel}>
            取消
          </Button>
        ) : null}
      </div>

      <div className="mt-6 grid gap-5 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-5">
          {/* 总进度 */}
          <Card className="flex flex-col items-center gap-6 p-6 sm:flex-row sm:p-8">
            <ProgressRing
              value={progress.status === 'success' ? 100 : overall}
              size={136}
              indeterminate={indeterminate}
            >
              <div className="text-center">
                {indeterminate ? (
                  <>
                    <Loader2 size={22} className="mx-auto animate-spin text-brand-600" />
                    <p className="mt-2 text-[11.5px] text-ink-400">处理中</p>
                  </>
                ) : (
                  <>
                    <p className="text-[26px] leading-none font-semibold text-ink-900 tabular-nums">
                      {progress.status === 'success' ? 100 : overall}
                      <span className="text-[14px] text-ink-400">%</span>
                    </p>
                    <p className="mt-1.5 text-[11.5px] text-ink-400">
                      {progress.status === 'success'
                        ? '已完成'
                        : cancelled
                          ? '已停止轮询'
                          : `阶段 ${Math.min(progress.stageIndex + 1, generationStages.length)}/${generationStages.length}`}
                    </p>
                  </>
                )}
              </div>
            </ProgressRing>
            <div className="min-w-0 flex-1 text-center sm:text-left">
              <p className="text-[15px] font-semibold text-ink-900">
                {progress.status === 'success'
                  ? '笔记已生成并保存到「我的笔记」'
                  : currentStatus}
              </p>
              <p className="mt-1.5 text-[13px] leading-6 text-ink-500">
                {progress.status === 'success'
                  ? '即将自动打开完整笔记，也可以点击下方按钮立即查看。'
                  : progress.status === 'error'
                    ? (progress.error ?? '请重试或更换文件')
                    : cancelled
                      ? '服务器没有取消接口，云端任务仍可能在后台继续。可以恢复查看真实进度，或重新上传一个新任务。'
                      : indeterminate
                        ? '已取得真实任务状态；后端未提供精确百分比，因此只展示当前阶段，不编造进度。'
                        : generationStages[progress.stageIndex]?.desc}
              </p>
              <div className="mt-4 flex flex-wrap justify-center gap-2 sm:justify-start">
                {note ? (
                  <ButtonLink to={`/notes/${note.id}`} icon={<ArrowRight size={16} />}>
                    立即查看笔记
                  </ButtonLink>
                ) : null}
                {canResume ? (
                  <Button variant="secondary" icon={<RotateCcw size={15} />} onClick={() => void run(job)}>
                    继续查看
                  </Button>
                ) : null}
                {progress.status === 'error' ? (
                  real ? (
                    <ButtonLink to="/upload" icon={<RotateCcw size={15} />}>
                      重新上传{mediaLabel}
                    </ButtonLink>
                  ) : (
                    <Button icon={<RotateCcw size={15} />} onClick={() => void run(job)}>
                      重新生成
                    </Button>
                  )
                ) : null}
                {cancelled ? (
                  <ButtonLink to="/upload" variant="secondary" icon={<RotateCcw size={15} />}>
                    重新上传
                  </ButtonLink>
                ) : null}
                <ButtonLink to="/notes" variant="outline" icon={<Sparkles size={15} />}>
                  稍后再看
                </ButtonLink>
              </div>
            </div>
          </Card>

          {/* 阶段列表 */}
          <Card className="p-4 sm:p-6">
            <SectionHeading
              title="生成步骤"
              desc={
                real
                  ? '阶段来自后端任务记录；后端没有精确百分比时显示不确定进度'
                  : '每个阶段完成后自动进入下一阶段'
              }
            />
            <ol className="relative space-y-1">
              {generationStages.map((stage, i) => {
                const state =
                  progress.status === 'success'
                    ? 'done'
                    : cancelled
                      ? i < progress.stageIndex
                        ? 'done'
                        : 'pending'
                      : i < progress.stageIndex
                        ? 'done'
                        : i === progress.stageIndex
                          ? progress.status === 'error'
                            ? 'error'
                            : 'active'
                          : 'pending'
                return (
                  <li key={stage.id} className="flex gap-3.5">
                    <div className="flex flex-col items-center">
                      <StageDot state={state} index={i} />
                      {i < generationStages.length - 1 ? (
                        <span
                          className={cn(
                            'mt-1 w-px flex-1',
                            state === 'done' ? 'bg-brand-300' : 'bg-ink-200',
                          )}
                        />
                      ) : null}
                    </div>
                    <div className={cn('pb-6', i === generationStages.length - 1 && 'pb-0')}>
                      <p
                        className={cn(
                          'text-[14.5px] font-semibold transition-colors',
                          state === 'pending' ? 'text-ink-400' : 'text-ink-900',
                        )}
                      >
                        {stage.label}
                        {state === 'active' ? (
                          <span className="ml-2 text-[12px] font-medium text-brand-600">
                            处理中
                          </span>
                        ) : null}
                        {state === 'done' ? (
                          <span className="ml-2 text-[12px] font-medium text-emerald-600">
                            完成
                          </span>
                        ) : null}
                      </p>
                      <p className="mt-1 text-[12.5px] leading-6 text-ink-500">{stage.desc}</p>
                      {state === 'active' ? (
                        <ProgressBar
                          value={progress.stagePercent}
                          indeterminate={indeterminate}
                          className="mt-2.5 max-w-xs"
                        />
                      ) : null}
                    </div>
                  </li>
                )
              })}
            </ol>
          </Card>
        </div>

        {/* 右栏：实时输出 */}
        <aside className="space-y-5">
          <Card className="p-4 sm:p-5">
            <SectionHeading
              title="实时输出"
              desc={real ? '真实 ASR 转写结果（来自 Paraformer）' : '模拟语音转写结果'}
            />
            <div
              ref={logRef}
              className="kn-prose max-h-56 overflow-y-auto rounded-lg bg-ink-950 p-3.5 font-mono text-[12px] leading-6 text-brand-100/90"
            >
              {transcript ? (
                <p>{transcript}</p>
              ) : progress.status === 'success' ? (
                <p className="text-emerald-300">转写完成，已生成结构化笔记。</p>
              ) : cancelled ? (
                <p className="text-brand-100/60">已停止本地轮询，转写可能仍在云端继续。</p>
              ) : (
                <p className="text-brand-100/40">
                  {real ? '等待 ASR 完成（轮询真实任务状态）…' : '等待音频流…'}
                </p>
              )}
              {progress.status === 'running' ? (
                <span className="ml-0.5 inline-block size-2 animate-pulse rounded-full bg-emerald-400 align-middle" />
              ) : null}
            </div>
          </Card>

          {note ? (
            <Card className="p-4 sm:p-5">
              <SectionHeading title="笔记结构预览" desc={`已按「${styleThemes[note.style].label}」风格排版`} />
              <div className="rounded-lg border border-line bg-white p-2">
                <NoteToc
                  items={outline}
                  active={outline[0]?.id ?? ''}
                  onJump={() => navigate(`/notes/${note.id}`)}
                  theme={styleThemes.standard}
                />
              </div>
            </Card>
          ) : null}

          <Card className="p-4 sm:p-5">
            <button
              type="button"
              onClick={() => setLogVisible((v) => !v)}
              className="flex w-full items-center justify-between text-[14px] font-semibold text-ink-900"
            >
              处理日志
              <span className="text-[12px] font-medium text-brand-600">
                {logVisible ? '收起' : '展开'}
              </span>
            </button>
            {logVisible ? (
              <ul className="mt-3 space-y-2">
                {progress.logs.map((line, i) => (
                  <li key={i} className="flex gap-2 text-[12.5px] leading-6 text-ink-600">
                    <Check size={13} className="mt-1 shrink-0 text-emerald-500" />
                    <span>{line}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-[12.5px] text-ink-400">共 {progress.logs.length} 条记录</p>
            )}
          </Card>
        </aside>
      </div>
    </div>
  )
}

function StageDot({ state, index }: { state: 'pending' | 'active' | 'done' | 'error'; index: number }) {
  if (state === 'done') {
    return (
      <span className="grid size-7 shrink-0 place-items-center rounded-full bg-brand-600 text-white">
        <Check size={14} strokeWidth={3} />
      </span>
    )
  }
  if (state === 'active') {
    return (
      <span className="kn-ring grid size-7 shrink-0 place-items-center rounded-full bg-white text-brand-600 ring-2 ring-brand-500">
        <Loader2 size={14} className="animate-spin" />
      </span>
    )
  }
  if (state === 'error') {
    return (
      <span className="grid size-7 shrink-0 place-items-center rounded-full bg-rose-500 text-white">
        <X size={14} strokeWidth={3} />
      </span>
    )
  }
  return (
    <span className="grid size-7 shrink-0 place-items-center rounded-full bg-ink-100 text-[12px] font-semibold text-ink-400">
      {index + 1}
    </span>
  )
}
