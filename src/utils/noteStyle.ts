import type { NoteStyle } from '../types'
import { styleMetas } from '../data/options'

/**
 * 四种排版风格的样式令牌。
 * 阅读器只通过这里取 className，切换风格即整页换肤，不需要改组件逻辑。
 * 注意：Tailwind 需要静态类名，因此所有 class 必须写成完整字面量。
 */
export interface StyleTheme {
  id: NoteStyle
  label: string
  /** 纸张容器 */
  sheet: string
  /** 纸张内边距：四种风格的版心留白差异明显，是「换肤」最直观的一层 */
  sheetPad: string
  /** 正文字体族 */
  base: string
  title: string
  subtitle: string
  meta: string
  /** 章节标题 */
  h2: string
  /** block 标题 */
  h3: string
  sectionGap: string
  divider: string
  p: string
  knowledgeCard: string
  knowledgeTitle: string
  formulaCard: string
  formulaName: string
  formulaBody: string
  exampleCard: string
  exampleHead: string
  answer: string
  pitfallCard: string
  wrongText: string
  rightText: string
  callout: { tip: string; warn: string; note: string }
  table: string
  th: string
  td: string
  chip: string
  keyPoint: string
  tocItem: string
  tocActive: string
}

export const styleThemes: Record<NoteStyle, StyleTheme> = {
  /* ---------------- 标准：蓝白 SaaS，卡片 + 轻阴影 ---------------- */
  standard: {
    id: 'standard',
    label: '标准',
    sheet: 'rounded-2xl border border-line bg-white shadow-card',
    sheetPad: 'px-5 py-6 sm:px-8 sm:py-9',
    base: 'font-sans text-ink-800',
    title: 'text-[26px] sm:text-[32px] font-semibold tracking-tight text-ink-900',
    subtitle: 'text-[15px] text-ink-500 mt-2',
    meta: 'text-[13px] text-ink-500',
    h2: 'flex items-center gap-2.5 text-[19px] font-semibold text-brand-800',
    h3: 'text-[15px] font-semibold text-ink-800 mb-3 flex items-center gap-2',
    sectionGap: 'space-y-6',
    divider: 'border-t border-line',
    p: 'text-[15px] leading-7 text-ink-700',
    knowledgeCard:
      'rounded-xl border border-line bg-ink-50/70 p-4 sm:p-5 transition-colors hover:border-brand-200',
    knowledgeTitle: 'text-[15px] font-semibold text-brand-700 mb-1.5',
    formulaCard: 'rounded-xl border border-brand-100 bg-brand-50/60 px-4 py-4',
    formulaName: 'text-[13px] font-medium text-brand-700',
    formulaBody:
      'mt-2 text-center text-[17px] sm:text-[19px] text-ink-900 font-serif overflow-x-auto',
    exampleCard: 'rounded-xl border border-line bg-white p-4 sm:p-5 shadow-card',
    exampleHead: 'text-[15px] font-semibold text-ink-900',
    answer:
      'rounded-lg bg-brand-600/5 border border-brand-100 px-3 py-2 text-[15px] font-semibold text-brand-800',
    pitfallCard: 'rounded-xl border border-amber-200 bg-amber-50/60 p-4 sm:p-5',
    wrongText: 'text-rose-700',
    rightText: 'text-emerald-700',
    callout: {
      tip: 'rounded-xl border border-emerald-200 bg-emerald-50/70 px-4 py-3',
      warn: 'rounded-xl border border-amber-200 bg-amber-50/70 px-4 py-3',
      note: 'rounded-xl border border-brand-100 bg-brand-50/70 px-4 py-3',
    },
    table: 'w-full border-collapse text-[14px]',
    th: 'bg-ink-50 text-left font-semibold text-ink-700 border border-line px-3 py-2',
    td: 'border border-line px-3 py-2 text-ink-600 align-top',
    chip: 'rounded-md bg-brand-50 px-2 py-0.5 text-[12px] font-medium text-brand-700',
    keyPoint:
      'flex gap-3 rounded-xl border border-line bg-white px-4 py-3 shadow-card',
    tocItem:
      'block w-full rounded-lg px-3 py-2 text-left text-[13.5px] text-ink-600 transition-colors hover:bg-ink-100',
    tocActive: 'bg-brand-50 text-brand-700 font-semibold',
  },

  /* ---------------- 素雅：暖灰留白，衬线标题，无阴影 ---------------- */
  elegant: {
    id: 'elegant',
    label: '素雅',
    sheet: 'rounded-none border border-ink-200 bg-[#fcfbf8]',
    sheetPad: 'px-6 py-9 sm:px-14 sm:py-14',
    base: 'font-sans text-ink-700 tracking-[0.01em]',
    title: 'font-serif text-[26px] sm:text-[32px] font-normal text-ink-800',
    subtitle: 'mt-3 text-[14px] italic text-ink-500 font-serif',
    meta: 'text-[12px] uppercase tracking-[0.18em] text-ink-400',
    h2: 'border-b border-ink-200 pb-2.5 font-serif text-[19px] font-normal text-ink-800',
    h3: 'mb-3 text-[13px] font-medium uppercase tracking-[0.16em] text-ink-500',
    sectionGap: 'space-y-8',
    divider: 'border-t border-ink-200',
    p: 'text-[15px] leading-8 text-ink-700',
    knowledgeCard: 'border-l-2 border-ink-300 pl-5 py-1',
    knowledgeTitle: 'font-serif text-[16px] text-ink-800 mb-2',
    formulaCard: 'border-y border-ink-200 px-4 py-5 bg-white/50',
    formulaName: 'text-[12px] tracking-[0.14em] uppercase text-ink-500',
    formulaBody: 'mt-3 text-center font-serif text-[19px] text-ink-800 overflow-x-auto',
    exampleCard: 'border border-ink-200 bg-white/60 px-5 py-5',
    exampleHead: 'font-serif text-[16px] text-ink-800',
    answer: 'border-t border-ink-200 pt-2 font-serif text-[16px] text-ink-800',
    pitfallCard: 'border border-ink-200 bg-[#f7f5f0] px-5 py-5',
    wrongText: 'text-ink-600 line-through decoration-rose-400 decoration-1',
    rightText: 'text-ink-800',
    callout: {
      tip: 'border-l-2 border-emerald-400 pl-4 py-1 bg-white/40',
      warn: 'border-l-2 border-amber-400 pl-4 py-1 bg-white/40',
      note: 'border-l-2 border-ink-300 pl-4 py-1 bg-white/40',
    },
    table: 'w-full border-collapse text-[14px]',
    th: 'border-b border-ink-300 px-2 py-2 text-left font-medium text-ink-600',
    td: 'border-b border-ink-200 px-2 py-2 text-ink-600 align-top',
    chip: 'rounded-full border border-ink-300 px-2.5 py-0.5 text-[11px] tracking-wide text-ink-600',
    keyPoint: 'flex gap-3 border-b border-ink-200 py-3 last:border-b-0',
    tocItem:
      'block w-full border-b border-ink-100 px-1 py-2.5 text-left text-[13.5px] text-ink-500 transition-colors hover:text-ink-800',
    tocActive: '!text-ink-900 font-medium',
  },

  /* ---------------- 书籍：纸面衬线、首行缩进、居中公式 ---------------- */
  book: {
    id: 'book',
    label: '书籍',
    sheet: 'border border-[#e0dacc] bg-[#fdfbf5] shadow-soft',
    sheetPad: 'px-6 py-8 sm:px-12 sm:py-12',
    base: 'font-serif text-[#33302a]',
    title: 'text-center font-serif text-[27px] sm:text-[34px] font-bold tracking-wide text-[#26231e]',
    subtitle: 'mt-3 text-center text-[14px] text-[#8b8477]',
    meta: 'text-[12px] tracking-[0.2em] text-[#8b8477]',
    h2: 'kn-rule text-center font-serif text-[20px] font-bold text-[#26231e] pt-6',
    h3: 'mb-3 text-[15px] font-bold text-[#4a4438]',
    sectionGap: 'space-y-7',
    divider: 'border-t border-[#e0dacc]',
    p: 'text-justify text-[16px] leading-[2] text-[#33302a] first-letter:font-serif',
    knowledgeCard: 'border-y border-[#e6e0d2] bg-[#faf7ee] px-5 py-4',
    knowledgeTitle: 'mb-1 font-serif text-[16px] font-bold text-[#26231e]',
    formulaCard: 'rounded-sm border border-[#e0dacc] bg-white/70 px-4 py-5',
    formulaName: 'text-[12px] text-[#8b8477]',
    formulaBody: 'mt-2 text-center font-serif text-[20px] text-[#26231e] overflow-x-auto',
    exampleCard: 'rounded-sm border border-[#ded7c6] bg-white/80 px-5 py-4',
    exampleHead: 'font-serif text-[16px] font-bold text-[#26231e]',
    answer: 'rounded-sm bg-[#f1ecdd] px-3 py-2 text-[15px] font-bold text-[#26231e]',
    pitfallCard: 'rounded-sm border-l-4 border-[#b8442f] bg-[#fbf1ec] px-5 py-4',
    wrongText: 'text-[#b8442f]',
    rightText: 'text-[#2f6b46]',
    callout: {
      tip: 'rounded-sm border border-[#cfe0d3] bg-[#f2f8f3] px-4 py-3',
      warn: 'rounded-sm border border-[#e7d3cd] bg-[#fbf1ec] px-4 py-3',
      note: 'rounded-sm border border-[#e0dacc] bg-[#f7f3e8] px-4 py-3',
    },
    table: 'w-full border-collapse text-[15px]',
    th: 'border border-[#ded7c6] bg-[#f1ecdd] px-3 py-2 text-left font-bold text-[#26231e]',
    td: 'border border-[#e0dacc] px-3 py-2 text-[#33302a] align-top',
    chip: 'rounded-sm border border-[#ded7c6] bg-[#f7f3e8] px-2 py-0.5 text-[12px] text-[#4a4438]',
    keyPoint: 'flex gap-3 border-b border-dashed border-[#ded7c6] pb-3 last:border-b-0',
    tocItem:
      'block w-full px-2 py-1.5 text-left font-serif text-[13.5px] text-[#6a6355] transition-colors hover:text-[#26231e]',
    tocActive: '!text-[#26231e] font-bold bg-[#f7f3e8]',
  },

  /* ---------------- 活泼：彩色块、粗边框、大圆角 ---------------- */
  lively: {
    id: 'lively',
    label: '活泼',
    sheet: 'rounded-3xl border-2 border-brand-100 bg-white shadow-soft',
    sheetPad: 'px-4 py-6 sm:px-6 sm:py-8',
    base: 'font-sans text-ink-800',
    title: 'text-[26px] sm:text-[32px] font-extrabold tracking-tight text-brand-700',
    subtitle: 'mt-2 text-[15px] font-medium text-ink-500',
    meta: 'text-[13px] font-semibold text-brand-600',
    h2: 'inline-flex items-center gap-2 rounded-full bg-brand-600 px-4 py-1.5 text-[15px] font-bold text-white',
    h3: 'mb-3 inline-flex items-center gap-2 rounded-full bg-amber-100 px-3 py-1 text-[13px] font-bold text-amber-800',
    sectionGap: 'space-y-6',
    divider: 'border-t-2 border-dashed border-brand-100',
    p: 'text-[15.5px] leading-8 text-ink-700',
    knowledgeCard: 'rounded-2xl bg-brand-50 p-4 ring-1 ring-brand-100',
    knowledgeTitle: 'mb-1.5 text-[16px] font-extrabold text-brand-800',
    formulaCard: 'rounded-2xl border-2 border-dashed border-violet-300 bg-violet-50 px-4 py-4',
    formulaName: 'text-[13px] font-bold text-violet-700',
    formulaBody: 'mt-2 text-center text-[19px] font-bold text-violet-900 font-serif overflow-x-auto',
    exampleCard: 'rounded-2xl border-2 border-emerald-200 bg-emerald-50 p-4 sm:p-5',
    exampleHead: 'text-[16px] font-extrabold text-emerald-800',
    answer:
      'rounded-xl bg-white px-3 py-2 text-[15px] font-extrabold text-emerald-700 ring-1 ring-emerald-200',
    pitfallCard: 'rounded-2xl border-2 border-rose-200 bg-rose-50 p-4 sm:p-5',
    wrongText: 'font-semibold text-rose-600',
    rightText: 'font-semibold text-emerald-700',
    callout: {
      tip: 'rounded-2xl bg-emerald-50 px-4 py-3 ring-1 ring-emerald-200',
      warn: 'rounded-2xl bg-rose-50 px-4 py-3 ring-1 ring-rose-200',
      note: 'rounded-2xl bg-brand-50 px-4 py-3 ring-1 ring-brand-200',
    },
    table: 'w-full border-separate border-spacing-0 text-[14px]',
    th: 'rounded-l-lg bg-brand-600 px-3 py-2 text-left font-bold text-white first:rounded-l-lg',
    td: 'border-b border-brand-100 bg-brand-50/40 px-3 py-2 text-ink-700 align-top',
    chip: 'rounded-full bg-amber-100 px-2.5 py-0.5 text-[12px] font-bold text-amber-800',
    keyPoint:
      'flex gap-3 rounded-2xl bg-gradient-to-r from-brand-50 to-white px-4 py-3 ring-1 ring-brand-100',
    tocItem:
      'block w-full rounded-xl px-3 py-2 text-left text-[13.5px] font-medium text-ink-600 transition-colors hover:bg-brand-50',
    tocActive: 'bg-brand-600 !text-white font-bold',
  },
}

export const styleOrder: NoteStyle[] = ['standard', 'elegant', 'book', 'lively']

export function styleName(style: NoteStyle): string {
  return styleMetas.find((s) => s.id === style)?.name ?? styleThemes[style].label
}
