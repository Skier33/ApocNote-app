import { cn } from '../../utils/cn'
import type { StyleTheme } from '../../utils/noteStyle'
import type { OutlineItem } from '../../utils/note'
import { BlockTag } from './BlockTag'

export function NoteToc({
  items,
  active,
  onJump,
  theme,
}: {
  items: OutlineItem[]
  active: string
  onJump: (id: string) => void
  theme: StyleTheme
}) {
  return (
    <nav aria-label="章节目录">
      <p className="mb-2 px-3 text-[11px] font-semibold tracking-[0.16em] text-ink-400 uppercase">
        章节目录
      </p>
      <ol className="space-y-0.5">
        {items.map((it, i) => (
          <li key={it.id}>
            <button
              type="button"
              onClick={() => onJump(it.id)}
              className={cn(theme.tocItem, active === it.id && theme.tocActive)}
            >
              <span className="flex items-baseline gap-2">
                <span className="w-4 shrink-0 text-[11.5px] text-ink-400 tabular-nums">
                  {String(i + 1).padStart(2, '0')}
                </span>
                <span className="min-w-0 flex-1 truncate">{it.title}</span>
              </span>
              <span className="mt-1 flex flex-wrap items-center gap-1 pl-6">
                {it.minutes ? (
                  <span className="shrink-0 text-[11px] whitespace-nowrap text-ink-400">
                    {it.minutes} 分钟
                  </span>
                ) : null}
                {it.marks.slice(0, 4).map((m) => (
                  <BlockTag key={m} type={m} />
                ))}
              </span>
            </button>
          </li>
        ))}
      </ol>
    </nav>
  )
}
