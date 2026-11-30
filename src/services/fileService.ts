import {
  AUDIO_EXT,
  MAX_AUDIO_FILE_MB,
  MAX_AUDIO_SECONDS,
  MAX_FILE_MB,
  MAX_VIDEO_FILE_MB,
  MAX_VIDEO_SECONDS,
  VIDEO_EXT,
} from '../data/options'
import type { MediaKind, UploadedFileMeta } from '../types'

/** mock = 第一阶段演示（512MB）；real = 真实 ASR（音频 2GB / 12h，视频 1GB / 4h） */
export type FileValidationMode = 'mock' | 'real'

function extensionOf(name: string): string {
  const lower = name.toLowerCase()
  return lower.slice(lower.lastIndexOf('.'))
}

function videoMime(type: string): boolean {
  return type.startsWith('video/') || type === 'application/mp4'
}

/** 校验：返回 null 表示通过，否则为中文错误原因 */
export function validateFile(
  file: File,
  mode: FileValidationMode = 'mock',
  media: MediaKind = 'audio',
): string | null {
  const ext = extensionOf(file.name)

  if (mode === 'real') {
    if (media === 'video') {
      if (!VIDEO_EXT.includes(ext)) {
        return `当前为课堂视频，只支持 ${VIDEO_EXT.join(' / ')}；音频请切换到课堂音频。`
      }
      if (file.type && !videoMime(file.type) && file.type !== 'application/octet-stream') {
        return `文件类型「${file.type}」不是受支持的视频类型，请选择 MP4 / MOV / M4V / WEBM`
      }
      if (file.size > MAX_VIDEO_FILE_MB * 1024 * 1024) {
        return `视频超过 ${MAX_VIDEO_FILE_MB / 1024}GB 上限；请截取需要处理的片段`
      }
      if (file.size === 0) return '文件为空，请重新选择'
      return null
    }

    const videoExt = ['.mp4', '.mov', '.m4v', '.webm']
    // 部分浏览器会把 .m4a 标成 video/mp4，后端也显式允许这种常见情况
    const isVideo = videoExt.includes(ext) || (file.type.startsWith('video/') && ext !== '.m4a')
    if (isVideo) {
      return '当前为课堂音频，只接受音频文件。请切换到「课堂视频」上传 MP4 / MOV / M4V / WEBM。'
    }
    const byAudioExt = AUDIO_EXT.includes(ext)
    // 后端按扩展名白名单校验；这里同样严格，避免上传后才被 415 拒绝
    if (!byAudioExt) {
      return `不支持的音频格式「${ext || file.type || '未知'}」，请上传 MP3 / WAV / M4A / AAC / OGG / FLAC`
    }
    if (file.size > MAX_AUDIO_FILE_MB * 1024 * 1024) {
      return `音频超过 ${MAX_AUDIO_FILE_MB / 1024}GB 上限（Paraformer 官方限制）`
    }
    if (file.size === 0) return '文件为空，请重新选择'
    return null
  }

  if (media === 'video') {
    const byExt = VIDEO_EXT.includes(ext)
    if (!byExt && !videoMime(file.type)) {
      return `当前为课堂视频，只支持 ${VIDEO_EXT.join(' / ')}`
    }
    if (file.size > MAX_FILE_MB * 1024 * 1024) return `视频超过 ${MAX_FILE_MB}MB 上限`
    if (file.size === 0) return '文件为空，请重新选择'
    return null
  }

  const byExt = AUDIO_EXT.includes(ext)
  const byMime = file.type.startsWith('audio/')
  if (!byExt && !byMime) return `不支持的音频格式「${ext || file.type || '未知'}」，请上传 MP3 / WAV / M4A / AAC / OGG / FLAC`
  if (file.size > MAX_FILE_MB * 1024 * 1024) return `文件超过 ${MAX_FILE_MB}MB 上限`
  if (file.size === 0) return '文件为空，请重新选择'
  return null
}

/** 读取元数据后的时长校验；读不到时长（0）时交给服务端最终校验 */
export function validateDuration(
  seconds: number,
  mode: FileValidationMode = 'mock',
  media: MediaKind = 'audio',
): string | null {
  if (media === 'video' && seconds > MAX_VIDEO_SECONDS) {
    return `视频时长超过 ${MAX_VIDEO_SECONDS / 3600} 小时上限，请截取需要处理的片段或先导出音频`
  }
  if (mode === 'real' && media === 'audio' && seconds > MAX_AUDIO_SECONDS) {
    return '音频时长超过 12 小时上限（Paraformer 官方限制），请拆分后再上传'
  }
  return null
}

export function mediaKindOf(file: File): MediaKind {
  const ext = extensionOf(file.name)
  // 扩展名优先：浏览器常把 .m4a 标成 video/mp4，不能因此判成视频
  if (VIDEO_EXT.includes(ext)) return 'video'
  if (AUDIO_EXT.includes(ext)) return 'audio'
  return file.type.startsWith('video/') ? 'video' : 'audio'
}

/** 通过 <audio>/<video> 读取真实时长；读不到（如某些 wav 头）返回 0 */
function probeDuration(file: File, kind: MediaKind): Promise<number> {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file)
    const el = document.createElement(kind)
    let done = false
    const finish = (value: number) => {
      if (done) return
      done = true
      URL.revokeObjectURL(url)
      el.removeAttribute('src')
      el.load()
      resolve(Number.isFinite(value) && value > 0 ? Math.round(value) : 0)
    }
    el.preload = 'metadata'
    el.onloadedmetadata = () => finish(el.duration)
    el.onerror = () => finish(0)
    el.src = url
    // Safari 等浏览器需要显式 load()
    el.load()
    setTimeout(() => finish(el.duration), 1500)
  })
}

/** 真正把本地文件读进来：取元信息 + 探测时长 */
export async function inspectFile(file: File): Promise<UploadedFileMeta> {
  const kind = mediaKindOf(file)
  const duration = await probeDuration(file, kind)
  return {
    name: file.name,
    size: file.size,
    type: file.type || (kind === 'audio' ? 'audio/mpeg' : 'video/mp4'),
    kind,
    duration,
  }
}

export function createPreviewUrl(file: File): string {
  return URL.createObjectURL(file)
}

export function revokePreviewUrl(url: string | null): void {
  if (url) URL.revokeObjectURL(url)
}

/**
 * File 对象无法写进 LocalStorage，因此当前待生成的原始文件只在内存里保留一份，
 * 第二阶段调用 ASR 接口时由 httpAiService 直接取用（页面刷新后需重新选择文件）。
 */
let rawFile: File | null = null

export function rememberRawFile(file: File | null): void {
  rawFile = file
}

export function getRawFile(): File | null {
  return rawFile
}
