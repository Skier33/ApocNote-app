import type { HTMLAttributes, ReactNode } from 'react'
import { cn } from '../../utils/cn'

export function Card({
  className,
  children,
  ...rest
}: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={cn('rounded-xl border border-line bg-white shadow-card', className)} {...rest}>
      {children}
    </div>
  )
}

interface SectionHeadingProps {
  title: ReactNode
  desc?: ReactNode
  action?: ReactNode
  className?: string
}

export function SectionHeading({ title, desc, action, className }: SectionHeadingProps) {
  return (
    <div className={cn('mb-4 flex items-end justify-between gap-4', className)}>
      <div className="min-w-0">
        <h2 className="text-[15px] font-semibold tracking-tight text-ink-900 sm:text-base">
          {title}
        </h2>
        {desc ? <p className="mt-1 text-[13px] text-ink-500">{desc}</p> : null}
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  )
}

/** 课程 / 标签头像色板 */
const ACCENT: Record<string, string> = {
  blue: 'bg-brand-100 text-brand-700',
  violet: 'bg-violet-100 text-violet-700',
  emerald: 'bg-emerald-100 text-emerald-700',
  amber: 'bg-amber-100 text-amber-800',
  rose: 'bg-rose-100 text-rose-700',
  cyan: 'bg-cyan-100 text-cyan-700',
}

export function CourseAvatar({
  name,
  accent = 'blue',
  size = 'md',
}: {
  name: string
  accent?: string
  size?: 'sm' | 'md' | 'lg'
}) {
  const dim =
    size === 'sm' ? 'size-8 text-[12px]' : size === 'lg' ? 'size-12 text-base' : 'size-10 text-sm'
  return (
    <span
      className={cn(
        'grid shrink-0 place-items-center rounded-lg font-semibold',
        dim,
        ACCENT[accent] ?? ACCENT.blue,
      )}
      aria-hidden
    >
      {name.slice(0, 1)}
    </span>
  )
}
