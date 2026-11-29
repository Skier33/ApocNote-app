import { Check } from 'lucide-react'
import { styleMetas } from '../../data/options'
import type { NoteStyle } from '../../types'
import { cn } from '../../utils/cn'

/** 每种风格的微缩预览（缩略骨架，直观体现差异） */
const THUMB: Record<NoteStyle, { shell: string; title: string; line: string; block: string }> = {
  standard: {
    shell: 'bg-white border border-line',
    title: 'bg-brand-600',
    line: 'bg-ink-200',
    block: 'bg-brand-50 border border-brand-100 rounded',
  },
  elegant: {
    shell: 'bg-[#fcfbf8] border border-ink-200',
    title: 'bg-ink-400',
    line: 'bg-ink-200',
    block: 'bg-white border-l-2 border-ink-300',
  },
  book: {
    shell: 'bg-[#fdfbf5] border border-[#e0dacc]',
    title: 'bg-[#4a4438]',
    line: 'bg-[#ded7c6]',
    block: 'bg-[#f7f3e8] border-y border-[#e0dacc]',
  },
  lively: {
    shell: 'bg-white border-2 border-brand-100 rounded-xl',
    title: 'bg-brand-600 rounded-full',
    line: 'bg-brand-100',
    block: 'bg-amber-50 border border-amber-200 rounded-lg',
  },
}

export function StylePicker({
  value,
  onChange,
}: {
  value: NoteStyle
  onChange: (style: NoteStyle) => void
}) {
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {styleMetas.map((s) => {
        const active = s.id === value
        const t = THUMB[s.id]
        return (
          <button
            key={s.id}
            type="button"
            onClick={() => onChange(s.id)}
            aria-pressed={active}
            className={cn(
              'group rounded-xl border p-3 text-left transition-all',
              active
                ? 'border-brand-600 bg-brand-50/60 ring-2 ring-brand-600/20'
                : 'border-line bg-white hover:border-brand-300 hover:bg-ink-50',
            )}
          >
            <div className={cn('rounded-lg p-2.5', t.shell)}>
              <span className={cn('block h-2 w-2/3 rounded-sm', t.title)} />
              <span className={cn('mt-1.5 block h-1.5 w-full rounded-sm', t.line)} />
              <span className={cn('mt-1 block h-1.5 w-4/5 rounded-sm', t.line)} />
              <span className={cn('mt-2 block h-7 w-full', t.block)} />
              <span className={cn('mt-1.5 block h-1.5 w-3/5 rounded-sm', t.line)} />
            </div>
            <div className="mt-2.5 flex items-center justify-between gap-1">
              <p
                className={cn(
                  'text-[14px] font-semibold',
                  active ? 'text-brand-800' : 'text-ink-800',
                )}
              >
                {s.name}
              </p>
              {active ? <Check size={15} className="shrink-0 text-brand-600" /> : null}
            </div>
            <p className="mt-1 text-[11.5px] leading-5 text-ink-500">{s.desc}</p>
          </button>
        )
      })}
    </div>
  )
}
