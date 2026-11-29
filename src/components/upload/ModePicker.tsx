import { Check, ListChecks, ScrollText } from 'lucide-react'
import { modeMetas } from '../../data/options'
import type { NoteMode } from '../../types'
import { cn } from '../../utils/cn'

const ICON = { detailed: ScrollText, concise: ListChecks } as const

export function ModePicker({
  value,
  onChange,
}: {
  value: NoteMode
  onChange: (mode: NoteMode) => void
}) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {modeMetas.map((m) => {
        const active = m.id === value
        const Icon = ICON[m.id]
        return (
          <button
            key={m.id}
            type="button"
            onClick={() => onChange(m.id)}
            aria-pressed={active}
            className={cn(
              'flex items-start gap-3 rounded-xl border p-4 text-left transition-all',
              active
                ? 'border-brand-600 bg-brand-50/60 ring-2 ring-brand-600/20'
                : 'border-line bg-white hover:border-brand-300',
            )}
          >
            <span
              className={cn(
                'grid size-9 shrink-0 place-items-center rounded-lg',
                active ? 'bg-brand-600 text-white' : 'bg-ink-100 text-ink-500',
              )}
            >
              <Icon size={17} />
            </span>
            <span className="min-w-0 flex-1">
              <span className="flex items-center justify-between gap-2">
                <span
                  className={cn(
                    'text-[14.5px] font-semibold',
                    active ? 'text-brand-800' : 'text-ink-800',
                  )}
                >
                  {m.name}
                </span>
                {active ? <Check size={15} className="shrink-0 text-brand-600" /> : null}
              </span>
              <span className="mt-1 block text-[12.5px] leading-5 text-ink-500">{m.desc}</span>
            </span>
          </button>
        )
      })}
    </div>
  )
}
