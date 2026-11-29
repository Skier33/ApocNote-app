import type { ReactNode } from 'react'
import {
  BookOpenCheck,
  CircleAlert,
  Lightbulb,
  Quote,
  Sigma,
  Sparkles,
  Target,
  TriangleAlert,
} from 'lucide-react'
import type { Formula, NoteBlock, SolvedExample } from '../../types'
import type { StyleTheme } from '../../utils/noteStyle'
import { renderMath } from '../../utils/math'
import { RichText } from '../ui/RichText'
import { cn } from '../../utils/cn'

interface BlockProps {
  block: NoteBlock
  theme: StyleTheme
  formulas: Map<string, Formula>
  /** 章节序号，用于例题/公式编号 */
  index: number
}

export function BlockRenderer({ block, theme, formulas, index }: BlockProps) {
  switch (block.type) {
    case 'text':
      return (
        <div>
          {block.heading ? <Heading theme={theme} icon={<BookOpenCheck size={15} />}>{block.heading}</Heading> : null}
          <div className="kn-prose space-y-3">
            {block.paragraphs.map((p, i) => (
              <p key={i} className={theme.p}>
                <RichText text={p} />
              </p>
            ))}
          </div>
        </div>
      )

    case 'knowledge':
      return (
        <div>
          <Heading theme={theme} icon={<Target size={15} />}>
            {block.heading ?? '知识点'}
          </Heading>
          <div className="space-y-3">
            {block.items.map((item, i) => (
              <div key={item.id} className={theme.knowledgeCard}>
                <p className={theme.knowledgeTitle}>
                  <span className="mr-1.5 text-ink-400 tabular-nums">{String(i + 1).padStart(2, '0')}</span>
                  <RichText text={item.title} />
                </p>
                <div className="kn-prose space-y-2">
                  {item.paragraphs.map((p, j) => (
                    <p key={j} className={theme.p}>
                      <RichText text={p} />
                    </p>
                  ))}
                </div>
                {item.bullets?.length ? (
                  <ul className="mt-2.5 space-y-1.5">
                    {item.bullets.map((b, j) => (
                      <li key={j} className="flex gap-2 text-[14px] leading-7 text-ink-600">
                        <span className="mt-[9px] size-1.5 shrink-0 rounded-full bg-brand-400" />
                        <span className={cn(theme.base)}>
                          <RichText text={b} />
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : null}
                {item.formulaRefs?.length ? (
                  <div className="mt-3 space-y-2 border-t border-dashed border-ink-200 pt-3">
                    {item.formulaRefs.map((ref) => {
                      const f = formulas.get(ref)
                      return f ? <FormulaBody key={ref} formula={f} theme={theme} compact /> : null
                    })}
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        </div>
      )

    case 'formula':
      return (
        <div>
          <Heading theme={theme} icon={<Sigma size={15} />}>
            {block.heading ?? '公式'}
          </Heading>
          <div className="grid gap-3">
            {block.items.map((f) => (
              <FormulaBody key={f.id} formula={f} theme={theme} />
            ))}
          </div>
        </div>
      )

    case 'example':
      return (
        <div>
          <Heading theme={theme} icon={<Sparkles size={15} />}>
            {block.heading ?? '课堂例题'}
          </Heading>
          <div className="space-y-4">
            {block.items.map((ex, i) => (
              <ExampleCard key={ex.id} example={ex} theme={theme} no={index * 10 + i + 1} />
            ))}
          </div>
        </div>
      )

    case 'pitfall':
      return (
        <div>
          <Heading theme={theme} icon={<TriangleAlert size={15} />}>
            {block.heading ?? '易错点'}
          </Heading>
          <div className="space-y-3">
            {block.items.map((p, i) => (
              <div key={p.id} className={theme.pitfallCard}>
                <p className="mb-2 text-[14.5px] font-semibold text-ink-900">
                  <span className="mr-1.5 text-ink-400">易错点 {i + 1}</span>
                  <RichText text={p.title} />
                </p>
                <div className="space-y-1.5 text-[14px] leading-7">
                  <p>
                    <span className="mr-1.5 font-semibold text-ink-500">✗ 常见错误</span>
                    <span className={theme.wrongText}>
                      <RichText text={p.wrong} />
                    </span>
                  </p>
                  <p>
                    <span className="mr-1.5 font-semibold text-ink-500">✓ 正确做法</span>
                    <span className={theme.rightText}>
                      <RichText text={p.right} />
                    </span>
                  </p>
                  <p className="text-ink-600">
                    <span className="mr-1.5 font-semibold text-ink-500">原因</span>
                    <RichText text={p.reason} />
                  </p>
                </div>
              </div>
            ))}
          </div>
        </div>
      )

    case 'list':
      return (
        <div>
          {block.heading ? <Heading theme={theme} icon={<Target size={15} />}>{block.heading}</Heading> : null}
          {block.ordered ? (
            <ol className="space-y-2">
              {block.items.map((it, i) => (
                <li key={i} className="flex gap-2.5">
                  <span className={cn('mt-0.5 grid size-5 shrink-0 place-items-center rounded-md text-[11.5px] font-bold', theme.chip)}>
                    {i + 1}
                  </span>
                  <span className={cn(theme.p, 'flex-1')}>
                    <RichText text={it} />
                  </span>
                </li>
              ))}
            </ol>
          ) : (
            <ul className="space-y-2">
              {block.items.map((it, i) => (
                <li key={i} className={cn('flex gap-2.5', theme.keyPoint)}>
                  <span className="mt-[10px] size-1.5 shrink-0 rounded-full bg-brand-500" />
                  <span className={cn(theme.p, 'flex-1')}>
                    <RichText text={it} />
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )

    case 'table':
      return (
        <div>
          {block.heading ? <Heading theme={theme} icon={<BookOpenCheck size={15} />}>{block.heading}</Heading> : null}
          <div className="overflow-x-auto rounded-lg border border-transparent">
            <table className={theme.table}>
              <thead>
                <tr>
                  {block.columns.map((c, i) => (
                    <th key={i} className={theme.th}>
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {block.rows.map((row, ri) => (
                  <tr key={ri}>
                    {row.map((cell, ci) => (
                      <td key={ci} className={theme.td}>
                        {ci === 0 ? <RichText text={cell} /> : <MathCell text={cell} />}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {block.caption ? (
            <p className="mt-2 text-[12px] text-ink-400">
              <RichText text={block.caption} />
            </p>
          ) : null}
        </div>
      )

    case 'callout': {
      const map = {
        tip: { icon: <Lightbulb size={16} />, cls: theme.callout.tip, label: '提示' },
        warn: { icon: <CircleAlert size={16} />, cls: theme.callout.warn, label: '注意' },
        note: { icon: <Quote size={16} />, cls: theme.callout.note, label: '课堂记录' },
      } as const
      const conf = map[block.tone]
      return (
        <aside className={conf.cls}>
          <p className="flex items-center gap-2 text-[13.5px] font-semibold text-ink-800">
            <span className="shrink-0">{conf.icon}</span>
            {block.heading || conf.label}
          </p>
          <p className={cn('mt-1.5', theme.p)}>
            <RichText text={block.content} />
          </p>
        </aside>
      )
    }
  }
}

function Heading({
  children,
  theme,
  icon,
}: {
  children: ReactNode
  theme: StyleTheme
  icon: ReactNode
}) {
  return (
    <h3 className={theme.h3}>
      <span className="text-brand-500">{icon}</span>
      {children}
    </h3>
  )
}

function FormulaBody({
  formula,
  theme,
  compact,
}: {
  formula: Formula
  theme: StyleTheme
  compact?: boolean
}) {
  return (
    <div className={cn(theme.formulaCard, compact && 'py-2.5')}>
      <p className={theme.formulaName}>{formula.name}</p>
      <p className={cn(theme.formulaBody, compact && 'text-[16px]')}>
        {renderMath(formula.display, formula.id)}
      </p>
      {formula.note ? (
        <p className="mt-2 text-center text-[12px] text-ink-400">
          <RichText text={formula.note} />
        </p>
      ) : null}
    </div>
  )
}

function ExampleCard({
  example,
  theme,
  no,
}: {
  example: SolvedExample
  theme: StyleTheme
  no: number
}) {
  return (
    <div className={theme.exampleCard}>
      <div className="flex flex-wrap items-center gap-2">
        <span className={theme.chip}>例题 {no}</span>
        <span className={theme.chip}>{example.topic}</span>
      </div>
      <p className={cn('mt-2.5', theme.exampleHead)}>
        <RichText text={example.title} />
      </p>
      <p className={cn('mt-1.5', theme.p)}>
        <span className="mr-1 font-semibold text-ink-500">题目</span>
        <RichText text={example.problem} />
      </p>
      <ol className="mt-3 space-y-2">
        {example.steps.map((s, i) => (
          <li key={i} className="flex gap-2.5">
            <span className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-md bg-ink-100 text-[11.5px] font-bold text-ink-500">
              {i + 1}
            </span>
            <span className={cn(theme.p, 'flex-1')}>
              <RichText text={s} />
            </span>
          </li>
        ))}
      </ol>
      <p className={cn('mt-3', theme.answer)}>
        <span className="mr-1.5 font-semibold">答案</span>
        {renderMath(example.answer, `${example.id}-a`)}
      </p>
      {example.hint ? (
        <p className="mt-2 text-[13px] leading-6 text-ink-500">
          <span className="mr-1 font-semibold text-brand-600">思路点拨</span>
          <RichText text={example.hint} />
        </p>
      ) : null}
      {example.variation ? (
        <p className="mt-1.5 text-[13px] leading-6 text-ink-500">
          <span className="mr-1 font-semibold text-brand-600">变式训练</span>
          <RichText text={example.variation} />
        </p>
      ) : null}
    </div>
  )
}

/** 表格单元格：直接按公式渲染，兼容 \\frac 之类的记法 */
function MathCell({ text }: { text: string }) {
  if (/\\frac|\\sqrt|[_^]\{?[0-9a-zA-ZΔθ′]/.test(text)) {
    return <span className="font-serif text-[1.02em] italic">{renderMath(text)}</span>
  }
  return <RichText text={text} />
}
