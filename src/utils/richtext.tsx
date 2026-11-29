import type { ReactNode } from 'react'
import { renderMath } from './math'

/**
 * 笔记正文内联渲染：**加粗** · ==重点高亮== · $行内公式$
 * 其余内容按纯文本输出，不做任何 HTML 注入。
 */

const PATTERN = /\*\*(.+?)\*\*|==(.+?)==|\$(.+?)\$/gs

export function parseInline(src: string): ReactNode[] {
  if (!src) return []
  const out: ReactNode[] = []
  let last = 0
  let n = 0
  for (const m of src.matchAll(PATTERN)) {
    const idx = m.index ?? 0
    if (idx > last) out.push(<span key={`t${n}-${idx}`}>{src.slice(last, idx)}</span>)
    if (m[1] !== undefined) {
      out.push(
        <strong key={`b${n}`} className="font-semibold text-ink-900">
          {renderMath(m[1], `b${n}`)}
        </strong>,
      )
    } else if (m[2] !== undefined) {
      out.push(
        <mark key={`m${n}`} className="kn-mark bg-transparent text-inherit">
          {renderMath(m[2], `m${n}`)}
        </mark>,
      )
    } else if (m[3] !== undefined) {
      out.push(
        <span
          key={`f${n}`}
          className="mx-[1px] font-serif text-[1.03em] text-ink-900 italic"
        >
          {renderMath(m[3], `f${n}`)}
        </span>,
      )
    }
    last = idx + m[0].length
    n += 1
  }
  if (last < src.length) out.push(<span key={`t-end`}>{src.slice(last)}</span>)
  return out
}

/** 去掉内联标记，用于生成摘要 / 搜索 / 题目文本 */
export function stripInline(src: string): string {
  return src.replace(PATTERN, (_m, a?: string, b?: string, c?: string) => a ?? b ?? c ?? '')
}
