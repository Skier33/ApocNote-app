import { useMemo, useState } from 'react'
import { Check, ChevronDown, Eye, Lightbulb, RotateCcw, X } from 'lucide-react'
import { Badge } from '../ui/Badge'
import type { Question } from '../../types'
import { renderMath } from '../../utils/math'
import { RichText } from '../ui/RichText'
import { cn } from '../../utils/cn'

const TYPE_LABEL = { choice: '选择题', fill: '填空题', short: '简答题' } as const
const TYPE_TONE = { choice: 'brand', fill: 'violet', short: 'success' } as const
const DIFF_LABEL = { 1: '基础', 2: '中等', 3: '较难' } as const

export function QuestionCard({ q, index }: { q: Question; index: number }) {
  const [picked, setPicked] = useState<string | null>(null)
  const [blanks, setBlanks] = useState<string[]>(() => splitBlanks(q.stem).map(() => ''))
  const [draft, setDraft] = useState('')
  const [open, setOpen] = useState(false)

  const parts = useMemo(() => splitBlanks(q.stem), [q.stem])
  const answers = useMemo(() => q.answer.split('|||').map((a) => a.trim()), [q.answer])

  const choiceRight = picked !== null && picked === q.answer
  const fillRight =
    blanks.length > 0 &&
    blanks.every((b, i) => i < answers.length && norm(b) === norm(answers[i]))
  const fillTouched = blanks.some((b) => b.trim())

  return (
    <article className="rounded-xl border border-line bg-white p-4 shadow-card sm:p-5">
      <div className="flex flex-wrap items-center gap-2">
        <span className="grid size-6 shrink-0 place-items-center rounded-md bg-ink-900 text-[12px] font-bold text-white tabular-nums">
          {index + 1}
        </span>
        <Badge tone={TYPE_TONE[q.type]}>{TYPE_LABEL[q.type]}</Badge>
        <Badge tone="neutral">{DIFF_LABEL[q.difficulty]}</Badge>
        <span className="text-[12px] text-ink-400">{q.knowledgePoint}</span>
        {q.courseName ? (
          <span className="ml-auto text-[12px] text-ink-400">{q.courseName}</span>
        ) : null}
      </div>

      <p className="mt-3 text-[15px] leading-8 text-ink-800">
        {parts.map((part, i) => (
          <span key={i}>
            <RichText text={part} />
            {i < parts.length - 1 ? (
              <input
                value={blanks[i] ?? ''}
                onChange={(e) =>
                  setBlanks((prev) => prev.map((b, j) => (j === i ? e.target.value : b)))
                }
                aria-label={`第 ${i + 1} 个空`}
                className="mx-1 inline-block h-8 w-28 rounded-md border-b-2 border-ink-300 bg-ink-50 px-2 align-middle text-center text-[14px] outline-none focus:border-brand-500 focus:bg-white"
              />
            ) : null}
          </span>
        ))}
      </p>

      {q.type === 'choice' && q.options?.length ? (
        <ul className="mt-3 space-y-2">
          {q.options.map((o) => {
            const isPicked = picked === o.key
            const isRight = o.key === q.answer
            const showState = picked !== null
            return (
              <li key={o.key}>
                <button
                  type="button"
                  onClick={() => setPicked(o.key)}
                  className={cn(
                    'flex w-full items-start gap-2.5 rounded-lg border px-3 py-2.5 text-left text-[14px] transition-colors',
                    showState && isRight
                      ? 'border-emerald-300 bg-emerald-50 text-emerald-900'
                      : showState && isPicked
                        ? 'border-rose-300 bg-rose-50 text-rose-900'
                        : 'border-line bg-white hover:border-brand-300 hover:bg-brand-50/40',
                  )}
                >
                  <span
                    className={cn(
                      'grid size-5 shrink-0 place-items-center rounded-full text-[11.5px] font-bold',
                      showState && isRight
                        ? 'bg-emerald-600 text-white'
                        : showState && isPicked
                          ? 'bg-rose-600 text-white'
                          : 'bg-ink-100 text-ink-500',
                    )}
                  >
                    {o.key}
                  </span>
                  <span className="flex-1 leading-7">
                    <RichText text={o.text} />
                  </span>
                  {showState && isRight ? <Check size={16} className="mt-1 shrink-0 text-emerald-600" /> : null}
                  {showState && isPicked && !isRight ? (
                    <X size={16} className="mt-1 shrink-0 text-rose-600" />
                  ) : null}
                </button>
              </li>
            )
          })}
        </ul>
      ) : null}

      {q.type === 'short' ? (
        <textarea
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          rows={3}
          placeholder="先自己写出答题要点，再对照参考答案自评…"
          className="mt-3 w-full resize-y rounded-lg border border-line bg-ink-50/60 px-3 py-2.5 text-[14px] leading-7 text-ink-800 outline-none placeholder:text-ink-400 focus:border-brand-500 focus:bg-white focus:ring-2 focus:ring-brand-500/15"
        />
      ) : null}

      {q.type === 'choice' && picked !== null ? (
        <p
          className={cn(
            'mt-3 inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[13px] font-semibold',
            choiceRight ? 'bg-emerald-50 text-emerald-700' : 'bg-rose-50 text-rose-700',
          )}
        >
          {choiceRight ? <Check size={14} /> : <X size={14} />}
          {choiceRight ? '回答正确' : `回答错误，正确答案是 ${q.answer}`}
          <button
            type="button"
            onClick={() => setPicked(null)}
            className="ml-1 inline-flex items-center gap-1 text-[12px] font-medium text-ink-500 hover:text-ink-800"
          >
            <RotateCcw size={12} />
            重做
          </button>
        </p>
      ) : null}

      {q.type === 'fill' && fillTouched ? (
        <p
          className={cn(
            'mt-3 inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[13px] font-semibold',
            fillRight ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-800',
          )}
        >
          {fillRight ? <Check size={14} /> : <Lightbulb size={14} />}
          {fillRight ? '全部填对' : '还有空未填对，可展开答案与解析对照'}
        </p>
      ) : null}

      <div className="mt-4 border-t border-line pt-3">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-brand-700 hover:text-brand-800"
        >
          <Eye size={14} />
          {open ? '收起答案与解析' : '查看正确答案与解析'}
          <ChevronDown size={14} className={cn('transition-transform', open && 'rotate-180')} />
        </button>
        {open ? (
          <div className="kn-fade-up mt-3 space-y-3">
            <div className="rounded-lg bg-brand-50/70 px-3.5 py-3 ring-1 ring-brand-100">
              <p className="text-[12.5px] font-semibold tracking-wide text-brand-700">正确答案</p>
              <div className="mt-1.5 space-y-1 text-[14.5px] font-medium text-ink-900">
                {q.type === 'fill'
                  ? answers.map((a, i) => (
                      <p key={i}>
                        第 {i + 1} 空：{renderMath(a, `${q.id}-ans-${i}`)}
                      </p>
                    ))
                  : q.type === 'short'
                    ? <p className="font-normal leading-7">{<RichText text={q.answer} />}</p>
                    : <p>{q.answer}</p>}
              </div>
            </div>
            <div className="rounded-lg bg-ink-50 px-3.5 py-3">
              <p className="text-[12.5px] font-semibold tracking-wide text-ink-500">解析</p>
              <p className="mt-1.5 text-[14px] leading-7 text-ink-700">
                <RichText text={q.analysis} />
              </p>
            </div>
          </div>
        ) : null}
      </div>
    </article>
  )
}

function splitBlanks(stem: string): string[] {
  return stem.split(/_{2,}/)
}

function norm(v: string): string {
  return v.replace(/\s+/g, '').replace(/[，,。.;；]/g, '').toLowerCase()
}
