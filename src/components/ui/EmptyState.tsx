import type { ReactNode } from 'react'

export function EmptyState({
  icon,
  title,
  desc,
  action,
}: {
  icon: ReactNode
  title: string
  desc?: string
  action?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-ink-200 bg-ink-50/60 px-6 py-12 text-center">
      <span className="grid size-12 place-items-center rounded-xl bg-white text-ink-400 shadow-card">
        {icon}
      </span>
      <p className="mt-3.5 text-[15px] font-semibold text-ink-800">{title}</p>
      {desc ? <p className="mt-1.5 max-w-sm text-[13px] leading-6 text-ink-500">{desc}</p> : null}
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  )
}
