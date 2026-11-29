import type { NoteBlock } from '../../types'

const MAP: Record<NoteBlock['type'], { label: string; cls: string }> = {
  text: { label: '讲解', cls: 'bg-ink-100 text-ink-500' },
  knowledge: { label: '知识点', cls: 'bg-brand-50 text-brand-600' },
  formula: { label: '公式', cls: 'bg-violet-50 text-violet-600' },
  example: { label: '例题', cls: 'bg-emerald-50 text-emerald-600' },
  pitfall: { label: '易错', cls: 'bg-amber-50 text-amber-700' },
  list: { label: '清单', cls: 'bg-ink-100 text-ink-500' },
  table: { label: '表格', cls: 'bg-cyan-50 text-cyan-700' },
  callout: { label: '提示', cls: 'bg-rose-50 text-rose-600' },
}

export function BlockTag({ type }: { type: NoteBlock['type'] }) {
  const m = MAP[type]
  return (
    <span className={`shrink-0 rounded whitespace-nowrap px-1.5 py-px text-[10.5px] leading-4 font-medium ${m.cls}`}>
      {m.label}
    </span>
  )
}
