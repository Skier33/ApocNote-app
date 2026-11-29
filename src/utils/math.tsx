import type { ReactNode } from 'react'

/**
 * 受限公式渲染器（MVP 自研，不引入 KaTeX）。
 * 支持：\frac{a}{b} · \sqrt{x} · ^{...} · _{...} · 以及直接书写的 Unicode 符号。
 * 反斜杠可省略（sqrt{} / frac{}{} 同样识别），避免模拟数据转义写错时渲染失败。
 */

type Token =
  | { kind: 'text'; value: string }
  | { kind: 'frac'; num: string; den: string }
  | { kind: 'sqrt'; body: string }
  | { kind: 'sup'; body: string }
  | { kind: 'sub'; body: string }

const CMDS = ['frac', 'sqrt'] as const

/** 未直接支持的 LaTeX 命令做 Unicode 降级，保证任何写法都不会渲染成乱码 */
const SYMBOLS: Record<string, string> = {
  to: '→', rightarrow: '→', Rightarrow: '⇒', gets: '←', infty: '∞',
  times: '×', cdot: '·', div: '÷', pm: '±', mp: '∓', leq: '≤', le: '≤',
  geq: '≥', ge: '≥', neq: '≠', ne: '≠', approx: '≈', equiv: '≡',
  sum: '∑', int: '∫', partial: '∂', nabla: '∇', propto: '∝',
  alpha: 'α', beta: 'β', gamma: 'γ', Delta: 'Δ', delta: 'δ', epsilon: 'ε',
  varepsilon: 'ε', zeta: 'ζ', eta: 'η', theta: 'θ', lambda: 'λ', mu: 'μ',
  nu: 'ν', xi: 'ξ', pi: 'π', rho: 'ρ', sigma: 'σ', tau: 'τ', phi: 'φ',
  chi: 'χ', psi: 'ψ', omega: 'ω', Omega: 'Ω', Gamma: 'Γ', Lambda: 'Λ',
  Sigma: 'Σ', Phi: 'Φ', prime: '′', in: '∈', notin: '∉', subset: '⊂',
  cup: '∪', cap: '∩', forall: '∀', exists: '∃', circ: '∘', ell: 'ℓ',
  langle: '⟨', rangle: '⟩', ldots: '…', cdots: '⋯', quad: ' ', qquad: '  ',
}

/**
 * 归一化：
 * 1) 还原被 JS 字符串转义吃掉反斜杠的命令（'\frac' → '\x0Crac' → '\frac'）；
 * 2) 省略反斜杠的 frac{}/sqrt{} 自动补全；
 * 3) 未支持的命令降级为 Unicode；
 * 4) \\, \{, \} 等排版转义还原。
 */
const ESCAPED: Record<string, string> = {
  '\b': '\\b',
  '\t': '\\t',
  '\n': '\\n',
  '\v': '\\v',
  '\f': '\\f',
  '\r': '\\r',
}

export function normalizeMath(src: string): string {
  return src
    // oxlint-disable-next-line no-control-regex -- 这里要匹配的正是被 JS 转义吞掉反斜杠后留下的控制字符
    .replace(/[\x08-\x0D]/g, (c) => ESCAPED[c] ?? c)
    .replace(/(?<![\\\w])frac\{/g, '\\frac{')
    .replace(/(?<![\\\w])sqrt\{/g, '\\sqrt{')
    .replace(/\\(lim|ln|log|sin|cos|tan|max|min|det|deg)(?![a-zA-Z])/g, '$1')
    .replace(/\\([a-zA-Z]+)/g, (m, name: string) =>
      CMDS.includes(name as (typeof CMDS)[number]) ? m : (SYMBOLS[name] ?? name),
    )
    .replace(/\\\{/g, '{')
    .replace(/\\}/g, '}')
    .replace(/\\ /g, ' ')
}

function readBraced(s: string, i: number): { body: string; next: number } {
  // s[i] === '{'
  let depth = 0
  for (let j = i; j < s.length; j += 1) {
    if (s[j] === '{') depth += 1
    else if (s[j] === '}') {
      depth -= 1
      if (depth === 0) return { body: s.slice(i + 1, j), next: j + 1 }
    }
  }
  return { body: s.slice(i + 1), next: s.length }
}

function readAtom(s: string, i: number): { body: string; next: number } {
  if (s[i] === '{') return readBraced(s, i)
  return { body: s[i] ?? '', next: i + 1 }
}

export function tokenizeMath(src: string): Token[] {
  const s = normalizeMath(src)
  const tokens: Token[] = []
  let buf = ''
  let i = 0
  const flush = () => {
    if (buf) {
      tokens.push({ kind: 'text', value: buf })
      buf = ''
    }
  }
  while (i < s.length) {
    const ch = s[i]
    if (ch === '\\' && CMDS.some((c) => s.startsWith(`\\${c}{`, i))) {
      const name = CMDS.find((c) => s.startsWith(`\\${c}{`, i))!
      flush()
      if (name === 'frac') {
        const a = readBraced(s, i + 5)
        const bStart = s[a.next] === '{' ? a.next : s.indexOf('{', a.next)
        const b = bStart >= 0 ? readBraced(s, bStart) : { body: '', next: a.next }
        tokens.push({ kind: 'frac', num: a.body, den: b.body })
        i = b.next
      } else {
        const a = readBraced(s, i + 5)
        tokens.push({ kind: 'sqrt', body: a.body })
        i = a.next
      }
      continue
    }
    if (ch === '^' || ch === '_') {
      flush()
      const a = readAtom(s, i + 1)
      tokens.push(ch === '^' ? { kind: 'sup', body: a.body } : { kind: 'sub', body: a.body })
      i = a.next
      continue
    }
    buf += ch
    i += 1
  }
  flush()
  return tokens
}

export function renderMath(src: string, keyPrefix = 'm'): ReactNode[] {
  return tokenizeMath(src).map((t, idx) => {
    const key = `${keyPrefix}-${idx}`
    switch (t.kind) {
      case 'text':
        return <span key={key}>{t.value}</span>
      case 'sup':
        return (
          <sup key={key} className="text-[0.72em]">
            {renderMath(t.body, `${key}s`)}
          </sup>
        )
      case 'sub':
        return (
          <sub key={key} className="text-[0.72em]">
            {renderMath(t.body, `${key}b`)}
          </sub>
        )
      case 'sqrt':
        return (
          <span key={key} className="inline-flex items-start">
            <span className="translate-y-[-1px]">√</span>
            <span className="border-t border-current px-[2px] pt-[1px]">
              {renderMath(t.body, `${key}r`)}
            </span>
          </span>
        )
      case 'frac':
        return (
          <span key={key} className="mx-[3px] inline-flex flex-col items-center align-middle leading-tight">
            <span className="border-b border-current px-[4px] text-[0.85em]">
              {renderMath(t.num, `${key}n`)}
            </span>
            <span className="px-[4px] text-[0.85em]">{renderMath(t.den, `${key}d`)}</span>
          </span>
        )
    }
  })
}
