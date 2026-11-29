import { Link } from 'react-router-dom'
import { ChevronRight } from 'lucide-react'
import type { ClassNote } from '../../types'
import { fromNow } from '../../utils/format'
import { noteStats } from '../../utils/note'
import { CourseAvatar } from '../ui/Card'

/** 首页「最近学习记录」用的紧凑行 */
export function NoteRow({ note, accent = 'blue' }: { note: ClassNote; accent?: string }) {
  const s = noteStats(note)
  return (
    <Link
      to={`/notes/${note.id}`}
      className="flex items-center gap-3 rounded-lg px-2.5 py-2.5 transition-colors hover:bg-ink-50"
    >
      <CourseAvatar name={note.courseName} accent={accent} size="sm" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-[14px] font-medium text-ink-800">{note.title}</p>
        <p className="mt-0.5 truncate text-[12px] text-ink-400">
          {note.courseName} · {s.knowledge} 知识点 · {s.examples} 例题
        </p>
      </div>
      <span className="hidden shrink-0 text-[12px] text-ink-400 sm:block">
        {fromNow(note.updatedAt)}
      </span>
      <ChevronRight size={16} className="shrink-0 text-ink-300" />
    </Link>
  )
}
