import type { GenerationStage, ModeMeta, StyleMeta } from '../types'

/** 四种排版风格（上传页与阅读器共用） */
export const styleMetas: StyleMeta[] = [
  {
    id: 'standard',
    name: '标准',
    desc: '蓝白卡片，结构清晰，最通用的复习排版',
    preview: 'rounded-xl border border-line bg-white p-3 shadow-card',
  },
  {
    id: 'elegant',
    name: '素雅',
    desc: '暖灰留白，细线分隔，适合长时间阅读',
    preview: 'rounded-xl border border-ink-200 bg-[#fcfbf8] p-3',
  },
  {
    id: 'book',
    name: '书籍',
    desc: '纸面质感，衬线正文，段落首行缩进',
    preview: 'rounded-xl border border-[#e0dacc] bg-[#fdfbf5] p-3 shadow-soft',
  },
  {
    id: 'lively',
    name: '活泼',
    desc: '彩色分区，大圆角高亮，适合考前速刷',
    preview: 'rounded-xl border-2 border-brand-100 bg-white p-3 shadow-soft',
  },
]

export const modeMetas: ModeMeta[] = [
  {
    id: 'detailed',
    name: '详细笔记',
    desc: '保留定义推导、补充结论与全部例题，适合系统复习',
  },
  {
    id: 'concise',
    name: '简洁笔记',
    desc: '只保留核心结论与高频考点，适合课后 10 分钟速览',
  },
]

/** 生成进度五个阶段（页面 C 按此顺序推进） */
export const generationStages: GenerationStage[] = [
  { id: 'upload', label: '文件上传', desc: '校验格式并传输课堂录音' },
  { id: 'transcribe', label: '音频转文字', desc: '语音识别，区分教师与学生发言' },
  { id: 'analyze', label: 'AI 分析知识点', desc: '抽取定义、公式、例题与易错点' },
  { id: 'compose', label: '生成结构化笔记', desc: '按所选风格重新排版' },
  { id: 'done', label: '完成', desc: '笔记已保存到「我的笔记」' },
]

/** 每个阶段的模拟耗时（毫秒），真实接入后由后端进度事件替换 */
export const stageDurations: Record<GenerationStage['id'], number> = {
  upload: 1200,
  transcribe: 2600,
  analyze: 2200,
  compose: 1800,
  done: 700,
}

/**
 * 真实模式音频：只收这 6 种；服务端会再次校验。
 * Mock 模式音频入口保持音频范围，视频走单独的「课堂视频」入口。
 */
export const AUDIO_EXT = ['.mp3', '.wav', '.m4a', '.aac', '.ogg', '.flac']

/** 真实模式视频：只提取音轨，不做画面理解 */
export const VIDEO_EXT = ['.mp4', '.mov', '.m4v', '.webm']

export const ACCEPTED_EXT = [...AUDIO_EXT, ...VIDEO_EXT]

export const ACCEPT_ATTR = ACCEPTED_EXT.join(',')

export const AUDIO_ACCEPT_ATTR = AUDIO_EXT.join(',')

export const VIDEO_ACCEPT_ATTR = VIDEO_EXT.join(',')

/** Mock 模式的本地演示上限 */
export const MAX_FILE_MB = 512

/** Paraformer 官方单文件上限：2 GB / 12 小时 */
export const MAX_AUDIO_FILE_MB = 2048

export const MAX_AUDIO_SECONDS = 12 * 60 * 60

/** 视频入口上限：1 GB / 4 小时（提取后的音频仍需满足 Paraformer 限制） */
export const MAX_VIDEO_FILE_MB = 1024

export const MAX_VIDEO_SECONDS = 4 * 60 * 60
