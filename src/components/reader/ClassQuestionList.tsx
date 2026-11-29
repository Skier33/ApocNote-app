import { useState, type ReactNode } from 'react'
import { ChevronDown, Clock4, Copy, TriangleAlert } from 'lucide-react'
import { Badge } from '../ui/Badge'
import { RichText } from '../ui/RichText'
import { useToast } from '../../hooks/useToast'
import type { ClassQuestion } from '../../types'
import type { StyleTheme } from '../../utils/noteStyle'
import { cn } from '../../utils/cn'

/**
 * 课堂例题与习题。
 *
 * 数据只来自 services/classQuestionService 对转录原文的识别结果：
 * 有题才渲染，没题调用方直接不挂载本组件（不允许出现空模块或占位标题）。
 * 答案与讲解严格区分「课堂明确给出」和「没有给出」，绝不展示推测内容。
 */
export function ClassQuestionList({
  questions,
  theme,
}: {
  questions: ClassQuestion[]
  theme: StyleTheme
}) {
  if (!questions.length) return null
  const reviewCount = questions.filter((q) => q.needs_review).length
  return (
    <section id="kn-class-questions" className={cn('kn-scroll mt-8 pt-7', theme.divider)}>
      <h2 className={theme.h2}>
        <Clock4 size={16} className="mr-1 text-brand-500" />
        课堂例题与习题
      </h2>
      <p className="mt-2 text-[12.5px] leading-6 text-ink-500">
        由 AI 从本节课录音转录原文中识别，共 {questions.length} 道，按课堂出现顺序排列
        {reviewCount ? `，其中 ${reviewCount} 道建议回听核对` : ''}。答案与讲解仅在课堂明确给出时展示。
      </p>
      <ol className="mt-4 space-y-3.5">
        {questions.map((q, i) => (
          <ClassQuestionCard key={q.question_id} q={q} index={i + 1} />
        ))}
      </ol>
    </section>
  )
}

function ClassQuestionCard({ q, index }: { q: ClassQuestion; index: number }) {
  const toast = useToast()
  const [open, setOpen] = useState<{ answer: boolean; solution: boolean; evidence: boolean }>({
    answer: false,
    solution: false,
    evidence: false,
  })
  const hasAnswer = q.answer !== null
  const hasSolution = q.solution !== null
  const answered = hasAnswer || hasSolution

  const toggle = (key: keyof typeof open) => setOpen((v) => ({ ...v, [key]: !v[key] }))

  return (
    <li className="rounded-lg border border-line bg-white px-4 py-3.5 sm:px-5 sm:py-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[12px] font-semibold text-ink-400 tabular-nums">
          {String(index).padStart(2, '0')}
        </span>
        <Badge tone="neutral">{q.question_type}</Badge>
        <Badge tone="neutral">{q.question_source}</Badge>
        {q.confidence === 'low' ? <Badge tone="warn">置信度较低</Badge> : null}
        <button
          type="button"
          onClick={() =>
            toast.push(
              `题目出现在录音 ${q.source_time}，接入播放器后可直接定位到该时间点`,
              'info',
            )
          }
          title="录音时间点"
          className="ml-auto inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-[12px] font-medium text-ink-500 transition-colors hover:bg-ink-50 hover:text-brand-700"
        >
          <Clock4 size={13} />
          <span className="tabular-nums">{q.source_time}</span>
        </button>
      </div>

      <p className="mt-2.5 text-[15px] leading-8 text-ink-800">
        <RichText text={q.question_content} />
      </p>

      {q.options.length ? (
        <ul className="mt-2 divide-y divide-line/70 border-y border-line/70">
          {q.options.map((o) => (
            <li key={o.key} className="flex gap-2 py-1.5 text-[14px] leading-7 text-ink-700">
              <span className="shrink-0 font-semibold text-ink-500 tabular-nums">{o.key}.</span>
              <RichText text={o.text} />
            </li>
          ))}
        </ul>
      ) : null}

      {q.needs_review ? (
        <p className="mt-2.5 flex items-start gap-1.5 text-[12.5px] leading-6 text-amber-700">
          <TriangleAlert size={13} className="mt-1 shrink-0" />
          {q.review_reason ?? '题目内容不完整，建议核对原始录音'}
        </p>
      ) : null}

      {q.repeated_at?.length ? (
        <p className="mt-1.5 text-[12px] text-ink-400">
          课堂重复讲解于 {q.repeated_at.join(' / ')}
        </p>
      ) : null}

      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-line pt-2.5">
        {answered ? (
          <>
            {hasAnswer ? (
              <Disclosure
                label="课堂答案"
                open={open.answer}
                onToggle={() => toggle('answer')}
                text={q.answer ?? ''}
              />
            ) : null}
            {hasSolution ? (
              <Disclosure
                label="老师讲解过程"
                open={open.solution}
                onToggle={() => toggle('solution')}
                text={q.solution ?? ''}
              />
            ) : null}
          </>
        ) : (
          <span className="text-[12.5px] text-ink-400">课堂未提供答案</span>
        )}
        <button
          type="button"
          onClick={() => toggle('evidence')}
          className="ml-auto inline-flex items-center gap-1.5 text-[12.5px] font-medium text-ink-400 transition-colors hover:text-ink-700"
        >
          <Copy size={13} />
          {open.evidence ? '收起转录原文' : '查看转录原文'}
          <ChevronDown size={13} className={cn('transition-transform', open.evidence && 'rotate-180')} />
        </button>
      </div>

      {open.answer ? (
        <Panel tone="brand">
          <p className="text-[14.5px] leading-7 text-ink-800">
            <RichText text={q.answer ?? ''} />
          </p>
        </Panel>
      ) : null}
      {open.solution ? (
        <Panel tone="plain">
          <p className="text-[14px] leading-7 text-ink-700">
            <RichText text={q.solution ?? ''} />
          </p>
        </Panel>
      ) : null}
      {open.evidence ? (
        <Panel tone="plain">
          <p className="text-[13px] leading-6 text-ink-500">
            「{q.evidence}」—— 识别依据（{q.confidence === 'high' ? '高' : q.confidence === 'medium' ? '中' : '低'}置信度）
          </p>
        </Panel>
      ) : null}
    </li>
  )
}

function Disclosure({
  label,
  open,
  onToggle,
  text,
}: {
  label: string
  open: boolean
  onToggle: () => void
  text: string
}) {
  return (
    <button
      type="button"
      onClick={onToggle}
      className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold text-brand-700 transition-colors hover:text-brand-800"
    >
      {label}
      {text.length > 48 ? <span className="font-normal text-ink-400">（{text.length} 字）</span> : null}
      <ChevronDown size={13} className={cn('transition-transform', open && 'rotate-180')} />
    </button>
  )
}

function Panel({ tone, children }: { tone: 'brand' | 'plain'; children: ReactNode }) {
  return (
    <div
      className={cn(
        'kn-fade-up mt-2.5 rounded-md px-3.5 py-2.5',
        tone === 'brand' ? 'bg-brand-50/60 ring-1 ring-brand-100' : 'bg-ink-50/70',
      )}
    >
      {children}
    </div>
  )
}
