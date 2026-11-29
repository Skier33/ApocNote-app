import type { ReactNode } from 'react'
import { cn } from '../../utils/cn'

export function ProgressBar({
  value,
  className,
  tone = 'brand',
  showLabel,
  size = 'md',
  indeterminate = false,
}: {
  /** 0 - 100 */
  value: number
  className?: string
  tone?: 'brand' | 'success' | 'amber'
  showLabel?: boolean
  size?: 'sm' | 'md'
  /** 后端没有精确百分比时使用：只显示脉冲条，不展示数字 */
  indeterminate?: boolean
}) {
  const v = Math.max(0, Math.min(100, value))
  const fill =
    tone === 'success' ? 'bg-emerald-500' : tone === 'amber' ? 'bg-amber-500' : 'bg-brand-600'
  return (
    <div className={cn('flex items-center gap-3', className)}>
      <div
        className={cn(
          'relative flex-1 overflow-hidden rounded-full bg-ink-200/70',
          size === 'sm' ? 'h-1' : 'h-1.5',
        )}
        role="progressbar"
        aria-busy={indeterminate || undefined}
        aria-valuenow={indeterminate ? undefined : Math.round(v)}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        {indeterminate ? (
          <div className={cn('h-full w-1/2 animate-pulse rounded-full opacity-70', fill)} />
        ) : (
          <div
            className={cn('h-full rounded-full transition-[width] duration-150 ease-out', fill)}
            style={{ width: `${v}%` }}
          />
        )}
      </div>
      {showLabel && !indeterminate ? (
        <span className="w-10 shrink-0 text-right text-[12px] font-medium tabular-nums text-ink-500">
          {Math.round(v)}%
        </span>
      ) : null}
    </div>
  )
}

/** 环形总进度（生成进度页中心）；indeterminate 时不显示任何百分比 */
export function ProgressRing({
  value,
  size = 132,
  stroke = 9,
  indeterminate = false,
  children,
}: {
  value: number
  size?: number
  stroke?: number
  indeterminate?: boolean
  children?: ReactNode
}) {
  const v = Math.max(0, Math.min(100, value))
  const r = (size - stroke) / 2
  const c = 2 * Math.PI * r
  return (
    <div className="relative grid place-items-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90" aria-busy={indeterminate || undefined}>
        <circle cx={size / 2} cy={size / 2} r={r} strokeWidth={stroke} className="stroke-ink-200/70" fill="none" />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          strokeWidth={stroke}
          strokeLinecap="round"
          className={cn(
            'stroke-brand-600 transition-[stroke-dashoffset] duration-200 ease-out',
            indeterminate && 'animate-pulse',
          )}
          fill="none"
          strokeDasharray={indeterminate ? `${c * 0.28} ${c}` : c}
          strokeDashoffset={indeterminate ? 0 : c - (c * v) / 100}
        />
      </svg>
      <div className="absolute inset-0 grid place-items-center">{children}</div>
    </div>
  )
}
