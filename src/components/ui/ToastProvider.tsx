import { useCallback, useMemo, useState, type ReactNode } from 'react'
import { AlertCircle, CheckCircle2, Info } from 'lucide-react'
import { ToastContext, type ToastApi, type ToastTone } from '../../hooks/useToast'
import { cn } from '../../utils/cn'
import { uid } from '../../utils/id'

interface ToastItem {
  id: string
  text: string
  tone: ToastTone
}

const ICON: Record<ToastTone, typeof Info> = {
  success: CheckCircle2,
  error: AlertCircle,
  info: Info,
}

const TONE_CLASS: Record<ToastTone, string> = {
  success: 'border-emerald-200 bg-white text-emerald-800',
  error: 'border-rose-200 bg-white text-rose-800',
  info: 'border-line bg-white text-ink-800',
}

/** 全局轻提示：所有「已保存 / 已生成 / 失败」反馈都走这里 */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([])

  const push = useCallback((text: string, tone: ToastTone = 'info') => {
    const item = { id: uid('toast'), text, tone }
    setItems((prev) => [...prev.slice(-2), item])
    setTimeout(() => {
      setItems((prev) => prev.filter((t) => t.id !== item.id))
    }, 2800)
  }, [])

  const api = useMemo<ToastApi>(() => ({ push }), [push])

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div className="kn-no-print pointer-events-none fixed inset-x-0 bottom-6 z-[60] flex flex-col items-center gap-2 px-4">
        {items.map((t) => {
          const Icon = ICON[t.tone]
          return (
            <div
              key={t.id}
              className={cn(
                'kn-fade-up pointer-events-auto flex max-w-[92vw] items-center gap-2 rounded-xl border px-4 py-2.5 text-sm font-medium shadow-lift',
                TONE_CLASS[t.tone],
              )}
            >
              <Icon size={17} className="shrink-0" />
              <span>{t.text}</span>
            </div>
          )
        })}
      </div>
    </ToastContext.Provider>
  )
}
