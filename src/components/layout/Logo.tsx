import { NotebookPen } from 'lucide-react'
import { cn } from '../../utils/cn'

/** ApocNote 文字 Logo：图标 + 英文标识 + 中文副名 */
export function Logo({
  compact = false,
  className,
  onDark = false,
}: {
  compact?: boolean
  className?: string
  onDark?: boolean
}) {
  return (
    <span className={cn('flex items-center gap-2.5', className)}>
      <span
        className={cn(
          'grid size-9 shrink-0 place-items-center rounded-[10px] shadow-sm',
          onDark ? 'bg-white/15 text-white' : 'bg-brand-800 text-white',
        )}
      >
        <NotebookPen size={19} strokeWidth={2} />
      </span>
      {!compact && (
        <span className="leading-none">
          <span
            className={cn(
              'block text-[17px] font-semibold tracking-tight',
              onDark ? 'text-white' : 'text-ink-900',
            )}
          >
            ApocNote
          </span>
          <span
            className={cn(
              'mt-1 block text-[11px] tracking-[0.22em]',
              onDark ? 'text-white/60' : 'text-ink-400',
            )}
          >
            启示录-课迹
          </span>
        </span>
      )}
    </span>
  )
}
