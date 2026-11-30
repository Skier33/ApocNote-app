import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, ClipboardList, FileAudio, FileVideo, Info, Sparkles, Wand2 } from 'lucide-react'
import { ModePicker } from '../components/upload/ModePicker'
import { StylePicker } from '../components/upload/StylePicker'
import { Dropzone } from '../components/upload/Dropzone'
import { Button } from '../components/ui/Button'
import { Card, SectionHeading } from '../components/ui/Card'
import {
  AUDIO_EXT,
  MAX_AUDIO_FILE_MB,
  MAX_VIDEO_FILE_MB,
  VIDEO_EXT,
} from '../data/options'
import { mockCourses } from '../data/mockCourses'
import { useSettings } from '../hooks/useSettings'
import { useToast } from '../hooks/useToast'
import { usingMockApi } from '../services/aiService'
import {
  createPreviewUrl,
  getRawFile,
  inspectFile,
  rememberRawFile,
  revokePreviewUrl,
  validateDuration,
  validateFile,
} from '../services/fileService'
import { storage } from '../services/storageService'
import type { MediaKind, UploadedFileMeta } from '../types'
import { formatMinutes } from '../utils/format'
import { styleName } from '../utils/noteStyle'
import { uid } from '../utils/id'

/** 没有本地文件时的示例录音元信息（方便直接体验完整流程） */
const SAMPLE_META: UploadedFileMeta = {
  name: '示例课堂录音-导数与微分.mp3',
  size: 78_643_200,
  type: 'audio/mpeg',
  kind: 'audio',
  duration: 5280,
}

export function UploadPage() {
  const navigate = useNavigate()
  const toast = useToast()
  const { settings, update } = useSettings()
  const real = !usingMockApi
  const mode = real ? 'real' : 'mock'

  const [meta, setMeta] = useState<UploadedFileMeta | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [inspecting, setInspecting] = useState(false)
  /** 音频 / 视频入口互斥：视频只提取音轨，避免把视频误当音频上传 */
  const [mediaMode, setMediaMode] = useState<MediaKind>('audio')

  const [courseName, setCourseName] = useState('')
  const [chapterLabel, setChapterLabel] = useState('')
  const [formError, setFormError] = useState<string | null>(null)
  /** 提交锁：防止连点「开始生成笔记」创建两套任务 */
  const [submitting, setSubmitting] = useState(false)
  const submitLock = useRef(false)
  const urlRef = useRef<string | null>(null)

  useEffect(
    () => () => {
      revokePreviewUrl(urlRef.current)
    },
    [],
  )

  const handleFile = async (picked: File) => {
    const invalid = validateFile(picked, mode, mediaMode)
    if (invalid) {
      setError(invalid)
      toast.push(invalid, 'error')
      return
    }
    revokePreviewUrl(urlRef.current)
    const url = createPreviewUrl(picked)
    urlRef.current = url
    setPreviewUrl(url)
    setError(null)
    rememberRawFile(picked)
    setInspecting(true)
    const info = await inspectFile(picked)
    const durationError = validateDuration(info.duration, mode, mediaMode)
    if (durationError) {
      rememberRawFile(null)
      revokePreviewUrl(url)
      urlRef.current = null
      setPreviewUrl(null)
      setMeta(null)
      setInspecting(false)
      setError(durationError)
      toast.push(durationError, 'error')
      return
    }
    setMeta(info)
    setInspecting(false)
    if (!courseName.trim()) {
      const guess = mockCourses.find((c) => picked.name.includes(c.name.slice(0, 4)))
      if (guess) setCourseName(guess.name)
    }
    toast.push(`已读取「${picked.name}」`, 'success')
  }

  const useSample = () => {
    if (real) {
      toast.push('真实模式不支持示例录音，请上传本地音频 / 视频文件', 'error')
      return
    }
    if (mediaMode === 'video') {
      toast.push('示例课堂录音仅用于音频入口；视频请选择本地 MP4 / MOV 文件', 'error')
      return
    }
    revokePreviewUrl(urlRef.current)
    urlRef.current = null
    setPreviewUrl(null)
    rememberRawFile(null)
    setMeta(SAMPLE_META)
    setError(null)
    if (!courseName.trim()) setCourseName('高等数学（上）')
    if (!chapterLabel.trim()) setChapterLabel('第二章 · 第 3 讲 导数与微分')
    toast.push('已载入示例课堂录音', 'success')
  }

  const clear = () => {
    revokePreviewUrl(urlRef.current)
    urlRef.current = null
    setPreviewUrl(null)
    setMeta(null)
    rememberRawFile(null)
    setError(null)
  }

  const switchMedia = (next: MediaKind) => {
    if (next === mediaMode) return
    clear()
    setMediaMode(next)
    setInspecting(false)
    setFormError(null)
  }

  const start = () => {
    if (submitLock.current) return
    const mediaLabel = mediaMode === 'video' ? '视频' : '音频'
    if (!meta) {
      setFormError(
        real
          ? `请先选择本地${mediaLabel}文件`
          : `请先选择课堂录音${mediaMode === 'video' ? '或视频' : ''}`,
      )
      toast.push('请先选择文件', 'error')
      return
    }
    if (real && !getRawFile()) {
      setFormError(`真实模式需要本地${mediaLabel}文件（示例录音仅用于 Mock 模式），请重新选择文件`)
      toast.push(`请重新选择本地${mediaLabel}文件`, 'error')
      return
    }
    if (meta.kind !== mediaMode) {
      setFormError(`当前入口是课堂${mediaLabel}，请重新选择对应文件`)
      toast.push('文件类型与入口不匹配', 'error')
      return
    }
    if (!courseName.trim()) {
      setFormError('请填写课程名称，笔记会归到对应课程下')
      toast.push('请填写课程名称', 'error')
      return
    }
    submitLock.current = true
    setSubmitting(true)
    setFormError(null)
    storage.saveJob({
      id: uid('job'),
      courseName: courseName.trim(),
      style: settings.style,
      mode: settings.mode,
      file: meta,
      chapterLabel: chapterLabel.trim() || undefined,
      createdAt: Date.now(),
      source: real ? 'real' : 'mock',
    })
    navigate('/progress')
  }

  return (
    <div className="mx-auto max-w-[1180px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <div className="max-w-2xl">
        <h1 className="text-[22px] font-semibold tracking-tight text-ink-900 sm:text-[26px]">
          上传课堂
        </h1>
        <p className="mt-2 text-[13.5px] leading-6 text-ink-500">
          {real
            ? '选择一段课堂录音或视频。视频只在后端用 FFmpeg 提取音轨（不做画面理解），随后与音频一样上传私有 OSS、调用 Paraformer 并整理成结构化笔记。'
            : mediaMode === 'video'
              ? 'Mock 演示不会真实提取视频音轨，也不会生成真实转写；仅用于展示上传与笔记界面。'
              : '选择一段课堂录音或录屏，设置课程与笔记偏好，ApocNote 会把它整理成结构化学习笔记。演示模式使用模拟数据，不产生真实转写。'}
        </p>
        <div
          className="mt-4 inline-flex rounded-lg bg-ink-100 p-1"
          role="tablist"
          aria-label="上传类型"
        >
          <button
            type="button"
            role="tab"
            aria-selected={mediaMode === 'audio'}
            onClick={() => switchMedia('audio')}
            className={
              mediaMode === 'audio'
                ? 'inline-flex items-center gap-1.5 rounded-md bg-white px-3 py-1.5 text-[13px] font-medium text-ink-900 shadow-sm'
                : 'inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-[13px] font-medium text-ink-500 hover:text-ink-700'
            }
          >
            <FileAudio size={14} />
            课堂音频
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mediaMode === 'video'}
            onClick={() => switchMedia('video')}
            className={
              mediaMode === 'video'
                ? 'inline-flex items-center gap-1.5 rounded-md bg-white px-3 py-1.5 text-[13px] font-medium text-ink-900 shadow-sm'
                : 'inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-[13px] font-medium text-ink-500 hover:text-ink-700'
            }
          >
            <FileVideo size={14} />
            课堂视频
          </button>
        </div>
      </div>

      <div className="mt-6 grid gap-5 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="space-y-5">
          <Card className="p-4 sm:p-5">
            <SectionHeading
              title={mediaMode === 'video' ? '课堂视频' : '课堂录音'}
              desc={
                mediaMode === 'video'
                  ? real
                    ? '仅提取音轨（FFmpeg），原始视频不会上传到 OSS；后续转写链路与音频完全一致'
                    : 'Mock 演示：文件只在本地浏览器读取，不会真实提取视频音轨'
                  : real
                    ? '上传到私有 OSS 后提交 Paraformer，音频格式由前后端双重校验'
                    : '支持拖拽上传，文件只在本地浏览器读取'
              }
            />
            <Dropzone
              meta={meta}
              previewUrl={previewUrl}
              error={error}
              inspecting={inspecting}
              real={real}
              media={mediaMode}
              onFile={handleFile}
              onClear={clear}
              onUseSample={useSample}
            />
          </Card>

          <Card className="p-4 sm:p-5">
            <SectionHeading title="课程信息" desc="用于把笔记归档到正确的课程" />
            <div className="grid gap-4 sm:grid-cols-2">
              <Field
                label="课程名称"
                required
                hint="可直接选择已有课程，或输入新课程"
              >
                <input
                  value={courseName}
                  onChange={(e) => {
                    setCourseName(e.target.value)
                    setFormError(null)
                  }}
                  list="apocnote-courses"
                  placeholder="例如：高等数学（上）"
                  className="h-11 w-full rounded-lg border border-line bg-white px-3 text-[14px] text-ink-800 outline-none transition-colors placeholder:text-ink-400 focus:border-brand-500 focus:ring-2 focus:ring-brand-500/15"
                />
                <datalist id="apocnote-courses">
                  {mockCourses.map((c) => (
                    <option key={c.id} value={c.name} />
                  ))}
                </datalist>
              </Field>
              <Field label="章节 / 主题" hint="留空时由文件名推断">
                <input
                  value={chapterLabel}
                  onChange={(e) => setChapterLabel(e.target.value)}
                  placeholder="例如：第二章 · 第 3 讲 导数与微分"
                  className="h-11 w-full rounded-lg border border-line bg-white px-3 text-[14px] text-ink-800 outline-none transition-colors placeholder:text-ink-400 focus:border-brand-500 focus:ring-2 focus:ring-brand-500/15"
                />
              </Field>
            </div>
          </Card>

          <Card className="p-4 sm:p-5">
            <SectionHeading title="笔记详略" desc="简洁模式只保留核心结论与高频考点" />
            <ModePicker value={settings.mode} onChange={(mode) => update({ mode })} />
          </Card>

          <Card className="p-4 sm:p-5">
            <SectionHeading title="排版风格" desc="生成后可在阅读器内随时切换" />
            <StylePicker value={settings.style} onChange={(style) => update({ style })} />
          </Card>

          {formError ? (
            <p className="rounded-lg bg-rose-50 px-4 py-3 text-[13px] text-rose-700 ring-1 ring-rose-200">
              {formError}
            </p>
          ) : null}

          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-[12.5px] text-ink-400">
              预计处理 {formatMinutes(meta?.duration ?? 0)}
              {mediaMode === 'video' ? '视频（仅音轨）' : '录音'} · 生成约 5 个步骤
            </p>
            <Button
              size="lg"
              onClick={start}
              loading={submitting}
              disabled={submitting}
              icon={<Wand2 size={18} />}
              className="w-full sm:w-auto"
            >
              {submitting ? '正在提交…' : '开始生成笔记'}
            </Button>
          </div>
        </div>

        {/* 侧栏说明 */}
        <aside className="space-y-4">
          <Card className="p-4 sm:p-5">
            <p className="flex items-center gap-2 text-[14px] font-semibold text-ink-900">
              <ClipboardList size={16} className="text-brand-600" />
              生成设置
            </p>
            <dl className="mt-3.5 space-y-3 text-[13px]">
              <Row label="文件">{meta ? meta.name : '未选择'}</Row>
              <Row label="课程">{courseName || '未填写'}</Row>
              <Row label="详略">{settings.mode === 'detailed' ? '详细笔记' : '简洁笔记'}</Row>
              <Row label="风格">{styleName(settings.style)}</Row>
            </dl>
            <Button
              variant="secondary"
              block
              className="mt-4"
              icon={<Sparkles size={16} />}
              onClick={useSample}
              disabled={real || mediaMode === 'video'}
            >
              {real
                ? '真实模式需上传本地文件'
                : mediaMode === 'video'
                  ? '视频入口不支持示例录音'
                  : '载入示例录音'}
            </Button>
          </Card>

          <Card className="p-4 sm:p-5">
            <p className="flex items-center gap-2 text-[14px] font-semibold text-ink-900">
              <Info size={16} className="text-brand-600" />
              支持的格式
            </p>
            <p className="mt-2.5 text-[12.5px] leading-6 text-ink-500">
              {(mediaMode === 'video' ? VIDEO_EXT : AUDIO_EXT).join(' · ')}
            </p>
            <ul className="mt-3 space-y-2 text-[12.5px] leading-6 text-ink-500">
              <li className="flex gap-2">
                <ArrowRight size={13} className="mt-1 shrink-0 text-brand-500" />
                {mediaMode === 'video'
                  ? '建议单节课堂视频（20-120 分钟）；只识别声音，画面不会被解析'
                  : '建议单节课录音（20-120 分钟），安静环境下效果最好'}
              </li>
              {mediaMode === 'video' ? (
                real ? (
                  <>
                    <li className="flex gap-2">
                      <ArrowRight size={13} className="mt-1 shrink-0 text-brand-500" />
                      视频需后端安装 FFmpeg；单文件上限 {MAX_VIDEO_FILE_MB / 1024}GB / 4 小时
                    </li>
                    <li className="flex gap-2">
                      <ArrowRight size={13} className="mt-1 shrink-0 text-brand-500" />
                      只提取第一条音轨，不做画面理解 / OCR / PPT 识别；无音轨的视频会明确失败
                    </li>
                    <li className="flex gap-2">
                      <ArrowRight size={13} className="mt-1 shrink-0 text-brand-500" />
                      提取后的音频上传私有 OSS，处理完成即删除；原始视频不会长期保存
                    </li>
                  </>
                ) : (
                  <li className="flex gap-2">
                    <ArrowRight size={13} className="mt-1 shrink-0 text-brand-500" />
                    Mock 演示：使用模拟数据，不会真实提取视频音轨，也不会上传文件
                  </li>
                )
              ) : real ? (
                <>
                  <li className="flex gap-2">
                    <ArrowRight size={13} className="mt-1 shrink-0 text-brand-500" />
                    单文件上限 {MAX_AUDIO_FILE_MB / 1024}GB / 12 小时（Paraformer 限制）
                  </li>
                  <li className="flex gap-2">
                    <ArrowRight size={13} className="mt-1 shrink-0 text-brand-500" />
                    音频上传到私有 OSS，转写完成后会删除临时文件；密钥只存在于后端
                  </li>
                </>
              ) : (
                <li className="flex gap-2">
                  <ArrowRight size={13} className="mt-1 shrink-0 text-brand-500" />
                  演示模式使用模拟数据，不产生真实转写，也不会上传文件
                </li>
              )}
            </ul>
          </Card>
        </aside>
      </div>
    </div>
  )
}

function Field({
  label,
  required,
  hint,
  children,
}: {
  label: string
  required?: boolean
  hint?: string
  children: ReactNode
}) {
  return (
    <label className="block">
      <span className="mb-1.5 flex items-center gap-1 text-[13px] font-medium text-ink-700">
        {label}
        {required ? <span className="text-rose-500">*</span> : null}
      </span>
      {children}
      {hint ? <span className="mt-1.5 block text-[11.5px] text-ink-400">{hint}</span> : null}
    </label>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <dt className="shrink-0 text-ink-400">{label}</dt>
      <dd className="min-w-0 truncate text-right font-medium text-ink-800">{children}</dd>
    </div>
  )
}
