import { modeMetas, styleMetas } from '../../data/options'
import type { NoteMode, NoteStyle } from '../../types'
import { cn } from '../../utils/cn'

const GROUP = 'flex gap-0.5 overflow-x-auto rounded-lg bg-ink-100 p-0.5'
const ITEM =
  'shrink-0 rounded-[6px] px-2.5 py-1.5 text-[12.5px] font-medium whitespace-nowrap transition-colors'
const ACTIVE = 'bg-white text-ink-900 shadow-sm'
const IDLE = 'text-ink-500 hover:text-ink-800'

export function StyleSwitcher({
  style,
  mode,
  onStyle,
  onMode,
}: {
  style: NoteStyle
  mode: NoteMode
  onStyle: (s: NoteStyle) => void
  onMode: (m: NoteMode) => void
}) {
  return (
    <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-4">
      <div className="flex items-center gap-2">
        <span className="shrink-0 text-[12px] font-medium text-ink-400">排版</span>
        <div className={GROUP} role="radiogroup" aria-label="排版风格">
          {styleMetas.map((s) => (
            <button
              key={s.id}
              type="button"
              role="radio"
              aria-checked={s.id === style}
              onClick={() => onStyle(s.id)}
              className={cn(ITEM, s.id === style ? ACTIVE : IDLE)}
            >
              {s.name}
            </button>
          ))}
        </div>
      </div>
      <div className="flex items-center gap-2">
        <span className="shrink-0 text-[12px] font-medium text-ink-400">详略</span>
        <div className={GROUP} role="radiogroup" aria-label="笔记详略">
          {modeMetas.map((m) => (
            <button
              key={m.id}
              type="button"
              role="radio"
              aria-checked={m.id === mode}
              onClick={() => onMode(m.id)}
              className={cn(ITEM, m.id === mode ? ACTIVE : IDLE)}
            >
              {m.id === 'detailed' ? '详细' : '简洁'}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
