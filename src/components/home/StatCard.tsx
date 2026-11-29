import type { ReactNode } from 'react'
import { cn } from '../../utils/cn'

export function StatCard({
  icon,
  label,
  value,
  unit,
  hint,
  tone = 'brand',
}: {
  icon: ReactNode
  label: string
  value: string | number
  unit?: string
  hint?: ReactNode
  tone?: 'brand' | 'violet' | 'emerald' | 'amber'
}) {
  const bg =
    tone === 'violet'
      ? 'bg-violet-50 text-violet-600'
      : tone === 'emerald'
        ? 'bg-emerald-50 text-emerald-600'
        : tone === 'amber'
          ? 'bg-amber-50 text-amber-600'
          : 'bg-brand-50 text-brand-600'
  return (
    <div className="rounded-xl border border-line bg-white p-4 shadow-card sm:p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[12.5px] font-medium text-ink-500">{label}</p>
          <p className="mt-2 flex items-baseline gap-1">
            <span className="text-[26px] leading-none font-semibold tracking-tight text-ink-900 tabular-nums">
              {value}
            </span>
            {unit ? <span className="text-[13px] font-medium text-ink-400">{unit}</span> : null}
          </p>
        </div>
        <span className={cn('grid size-9 shrink-0 place-items-center rounded-lg', bg)}>
          {icon}
        </span>
      </div>
      {hint ? <p className="mt-3 text-[12px] text-ink-400">{hint}</p> : null}
    </div>
  )
}
