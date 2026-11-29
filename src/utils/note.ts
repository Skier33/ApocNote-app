import type {
  ClassNote,
  Formula,
  KnowledgeItem,
  NoteBlock,
  NoteChapter,
  NoteMode,
  Pitfall,
  SolvedExample,
} from '../types'

/** 按类型取出全笔记的 block */
export function collectBlocks<K extends NoteBlock['type']>(
  note: ClassNote,
  type: K,
): Extract<NoteBlock, { type: K }>[] {
  const out: Extract<NoteBlock, { type: K }>[] = []
  for (const ch of note.chapters) {
    for (const b of ch.blocks) {
      if (b.type === type) out.push(b as Extract<NoteBlock, { type: K }>)
    }
  }
  return out
}

/** 把某类 block 的条目摊平 */
export function allKnowledge(note: ClassNote): KnowledgeItem[] {
  const acc: KnowledgeItem[] = []
  for (const b of collectBlocks(note, 'knowledge')) acc.push(...b.items)
  return acc
}

export function allFormulas(note: ClassNote): Formula[] {
  const acc: Formula[] = []
  for (const b of collectBlocks(note, 'formula')) acc.push(...b.items)
  return acc
}

export function allExamples(note: ClassNote): SolvedExample[] {
  const acc: SolvedExample[] = []
  for (const b of collectBlocks(note, 'example')) acc.push(...b.items)
  return acc
}

export function allPitfalls(note: ClassNote): Pitfall[] {
  const acc: Pitfall[] = []
  for (const b of collectBlocks(note, 'pitfall')) acc.push(...b.items)
  return acc
}

export function findFormula(note: ClassNote, id: string): Formula | undefined {
  return allFormulas(note).find((f) => f.id === id)
}

export interface NoteStat {
  chapters: number
  knowledge: number
  formulas: number
  examples: number
  pitfalls: number
  /** 中文字符数近似值，用于「AI 整理出多少字」 */
  chars: number
}

function blockText(block: NoteBlock): string {
  switch (block.type) {
    case 'text':
      return block.paragraphs.join('')
    case 'knowledge':
      return block.items
        .map((i) => i.title + i.paragraphs.join('') + (i.bullets ?? []).join(''))
        .join('')
    case 'formula':
      return block.items.map((f) => f.name + (f.note ?? '')).join('')
    case 'example':
      return block.items.map((e) => e.title + e.problem + e.steps.join('') + e.answer).join('')
    case 'pitfall':
      return block.items.map((p) => p.title + p.wrong + p.right + p.reason).join('')
    case 'list':
      return block.items.join('')
    case 'table':
      return block.columns.join('') + block.rows.flat().join('')
    case 'callout':
      return block.heading + block.content
  }
}

export function noteStats(note: ClassNote): NoteStat {
  const raw =
    note.summary +
    note.chapters.map((c) => c.blocks.map(blockText).join('')).join('') +
    note.keyTakeaways.join('')
  return {
    chapters: note.chapters.length,
    knowledge: allKnowledge(note).length,
    formulas: allFormulas(note).length,
    examples: allExamples(note).length,
    pitfalls: allPitfalls(note).length,
    chars: raw.replace(/\s/g, '').length,
  }
}

/* ------------------------------------------------------------------ */
/* 详细 / 简洁 模式                                                     */
/* ------------------------------------------------------------------ */

function projectBlock(block: NoteBlock, mode: NoteMode): NoteBlock | null {
  if (mode === 'detailed') return block
  if ('detailOnly' in block && block.detailOnly) return null
  if (block.type === 'knowledge') {
    const items = block.items.filter((i) => !i.detailOnly)
    if (!items.length) return null
    return { ...block, items }
  }
  return block
}

/**
 * 生成某个模式下的「视图笔记」。
 * 不修改原始数据，因此切换模式时的目录锚点保持稳定。
 */
export function projectNote(note: ClassNote, mode: NoteMode): ClassNote {
  if (mode === 'detailed') return note
  const chapters: NoteChapter[] = note.chapters
    .map((ch) => {
      const blocks = ch.blocks
        .map((b) => projectBlock(b, mode))
        .filter((b): b is NoteBlock => b !== null)
      return { ...ch, blocks }
    })
    .filter((ch) => ch.blocks.length > 0)
  return { ...note, mode, chapters }
}

/** 目录（阅读页侧栏） */
export interface OutlineItem {
  id: string
  title: string
  minutes?: number
  /** 该章包含的内容类型，用于目录右侧小标签 */
  marks: NoteBlock['type'][]
}

export function buildOutline(note: ClassNote): OutlineItem[] {
  return note.chapters.map((ch) => ({
    id: ch.id,
    title: ch.title,
    minutes: ch.minutes,
    marks: Array.from(new Set(ch.blocks.map((b) => b.type))),
  }))
}

export function chapterTitle(note: ClassNote, id: string): string {
  return note.chapters.find((c) => c.id === id)?.title ?? ''
}
