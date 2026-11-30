import { useRef, useState, type DragEvent } from 'react'
import { FileAudio, FileVideo, Sparkles, Trash2, UploadCloud } from 'lucide-react'
import {
  AUDIO_ACCEPT_ATTR,
  AUDIO_EXT,
  MAX_AUDIO_FILE_MB,
  MAX_FILE_MB,
  MAX_VIDEO_FILE_MB,
  MAX_VIDEO_SECONDS,
  VIDEO_ACCEPT_ATTR,
  VIDEO_EXT,
} from '../../data/options'
import type { MediaKind, UploadedFileMeta } from '../../types'
import { formatBytes, formatClock } from '../../utils/format'
import { cn } from '../../utils/cn'

interface DropzoneProps {
  meta: UploadedFileMeta | null
  previewUrl: string | null
  error: string | null
  inspecting: boolean
  /** true = 第四阶段真实模式：音频 2GB / 12h，视频 1GB / 4h，绝不把文件说成“仅在本地” */
  real?: boolean
  /** 当前上传入口：音频 / 视频（视频只提取音轨） */
  media?: MediaKind
  onFile: (file: File) => void
  onClear: () => void
  onUseSample: () => void
}

export function Dropzone({
  meta,
  previewUrl,
  error,
  inspecting,
  real = false,
  media = 'audio',
  onFile,
  onClear,
  onUseSample,
}: DropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const isVideoEntry = media === 'video'
  const acceptAttr = isVideoEntry ? VIDEO_ACCEPT_ATTR : AUDIO_ACCEPT_ATTR

  const pick = (list: FileList | null) => {
    const f = list?.[0]
    if (f) onFile(f)
  }

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    setOver(false)
    pick(e.dataTransfer.files)
  }

  if (meta) {
    const isVideo = meta.kind === 'video'
    return (
      <div className="rounded-xl border border-line bg-white p-4 shadow-card sm:p-5">
        <div className="flex items-start gap-3.5">
          <span
            className={cn(
              'grid size-11 shrink-0 place-items-center rounded-lg',
              isVideo ? 'bg-violet-50 text-violet-600' : 'bg-brand-50 text-brand-600',
            )}
          >
            {isVideo ? <FileVideo size={20} /> : <FileAudio size={20} />}
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-[14.5px] font-semibold text-ink-900">{meta.name}</p>
            <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[12.5px] text-ink-500">
              <span>{formatBytes(meta.size)}</span>
              <span className="text-ink-300">·</span>
              <span>{meta.type || (isVideo ? 'video' : 'audio')}</span>
              <span className="text-ink-300">·</span>
              <span>{meta.duration ? formatClock(meta.duration) : '时长未识别'}</span>
              {inspecting ? <span className="text-brand-500">读取中…</span> : null}
            </p>
          </div>
          <button
            type="button"
            onClick={onClear}
            aria-label="移除文件"
            className="grid size-8 shrink-0 place-items-center rounded-lg text-ink-400 hover:bg-rose-50 hover:text-rose-600"
          >
            <Trash2 size={16} />
          </button>
        </div>

        {previewUrl ? (
          <div className="mt-4 overflow-hidden rounded-lg border border-line bg-ink-50">
            {isVideo ? (
              <video
                src={previewUrl}
                controls
                preload="metadata"
                className="max-h-64 w-full bg-ink-900"
              />
            ) : (
              <div className="px-4 py-4">
                <WaveBars />
                <audio src={previewUrl} controls preload="metadata" className="mt-3 w-full" />
              </div>
            )}
          </div>
        ) : null}

        <p className="mt-3 text-[12px] text-ink-400">
          {real
            ? isVideo
              ? '真实模式：视频仅在后端用 FFmpeg 提取音轨，原始视频不上传 OSS；处理结束后删除临时文件。'
              : '真实模式：音频会先上传到私有 OSS，Paraformer 转写完成后后台会删除临时对象。'
            : isVideo
              ? 'Mock 演示：文件仅在本地浏览器读取，不会上传，也不会真实提取视频音轨。'
              : '演示模式：文件仅在本地浏览器读取，不会上传到任何服务器。'}
        </p>
      </div>
    )
  }

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault()
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={onDrop}
      onClick={() => inputRef.current?.click()}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          inputRef.current?.click()
        }
      }}
      role="button"
      tabIndex={0}
      aria-label={isVideoEntry ? '选择或拖拽课堂视频文件' : '选择或拖拽课堂录音文件'}
      className={cn(
        'cursor-pointer rounded-xl border-2 border-dashed p-8 text-center transition-colors sm:p-12',
        over
          ? 'border-brand-500 bg-brand-50/70'
          : 'border-ink-300 bg-white hover:border-brand-400 hover:bg-ink-50/60',
      )}
    >
      <input
        ref={inputRef}
        type="file"
        accept={acceptAttr}
        className="hidden"
        onChange={(e) => {
          pick(e.target.files)
          e.target.value = ''
        }}
      />
      <span
        className={cn(
          'mx-auto grid size-14 place-items-center rounded-2xl transition-colors',
          over ? 'bg-brand-600 text-white' : 'bg-brand-50 text-brand-600',
        )}
      >
        <UploadCloud size={26} strokeWidth={1.8} />
      </span>
      <p className="mt-4 text-[15px] font-semibold text-ink-800">
        {isVideoEntry
          ? '拖拽课堂视频到这里，或点击选择文件'
          : '拖拽课堂录音到这里，或点击选择文件'}
      </p>
      <p className="mt-1.5 text-[13px] text-ink-500">
        {real
          ? isVideoEntry
            ? `支持 ${VIDEO_EXT.join(' / ')}，单文件不超过 ${MAX_VIDEO_FILE_MB / 1024}GB / ${MAX_VIDEO_SECONDS / 3600} 小时（仅提取音轨）`
            : `支持 ${AUDIO_EXT.join(' / ')}，单文件不超过 ${MAX_AUDIO_FILE_MB / 1024}GB / 12 小时`
          : isVideoEntry
            ? `支持 ${VIDEO_EXT.join(' / ')}，单文件不超过 ${MAX_FILE_MB}MB；Mock 演示，不会真实提取视频音轨`
            : `支持 ${AUDIO_EXT.join(' / ')}，单文件不超过 ${MAX_FILE_MB}MB`}
      </p>
      {error ? (
        <p className="mx-auto mt-3 max-w-md rounded-lg bg-rose-50 px-3 py-2 text-[13px] text-rose-700 ring-1 ring-rose-200">
          {error}
        </p>
      ) : null}
      {!real && !isVideoEntry ? (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation()
            onUseSample()
          }}
          className="mx-auto mt-5 inline-flex items-center gap-1.5 rounded-lg bg-ink-100 px-3 py-2 text-[13px] font-medium text-ink-700 hover:bg-ink-200"
        >
          <Sparkles size={14} />
          没有录音文件？使用示例课堂录音
        </button>
      ) : null}
    </div>
  )
}

/** 纯装饰的音频波形 */
function WaveBars() {
  const heights = [10, 18, 26, 14, 30, 22, 12, 28, 20, 34, 16, 24, 11, 21, 29, 15, 25, 19, 9, 17]
  return (
    <div className="flex h-12 items-center justify-center gap-[3px]" aria-hidden>
      {heights.map((h, i) => (
        <span
          key={i}
          className="w-[3px] rounded-full bg-brand-300"
          style={{ height: `${h + 8}px` }}
        />
      ))}
    </div>
  )
}
