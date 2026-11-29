import { Link } from 'react-router-dom'
import type { ReactNode } from 'react'
import { Clock, Download, Eye, FileAudio, FileVideo, Trash2 } from 'lucide-react'
import type { ClassNote } from '../../types'
import { formatMinutes } from '../../utils/format'
import { noteStats } from '../../utils/note'
import { styleName } from '../../utils/noteStyle'
import { cn } from '../../utils/cn'
import { CourseAvatar } from '../ui/Card'
import { Badge } from '../ui/Badge'

interface NoteCardProps {
  note: ClassNote
  accent?: string
  onDelete?: (id: string) => void
  onExport?: (id: string) => void
  /** 二次确认状态由外层持有，保证同一时间只有一个卡片处于确认态 */
  confirmingDelete?: boolean
  onAskDelete?: (id: string) => void
  onCancelDelete?: () => void
}

export function NoteCard({
  note,
  accent = 'blue',
  onDelete,
  onExport,
  confirmingDelete,
  onAskDelete,
  onCancelDelete,
}: NoteCardProps) {
  const s = noteStats(note)
  const source = note.source
  return (
    <article className="group rounded-xl border border-line bg-white p-4 shadow-card transition-all hover:border-brand-200 hover:shadow-soft sm:p-5">
      <div className="flex gap-3.5">
        <CourseAvatar name={note.courseName} accent={accent} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <Link
              to={`/notes/${note.id}`}
              className="truncate text-[15px] font-semibold text-ink-900 hover:text-brand-700"
            >
              {note.title}
            </Link>
            <Badge tone="brand" className="hidden sm:inline-flex">
              {styleName(note.style)}
            </Badge>
            {note.mode === 'concise' ? <Badge tone="neutral">简洁</Badge> : null}
          </div>

          <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12.5px] text-ink-500">
            <span className="font-medium text-ink-600">{note.courseName}</span>
            <span className="text-ink-300">·</span>
            <span>{note.chapterLabel}</span>
            <span className="text-ink-300">·</span>
            <span>{note.lessonDate}</span>
            {source ? (
              <>
                <span className="text-ink-300">·</span>
                <span className="inline-flex items-center gap-1">
                  {source.kind === 'video' ? <FileVideo size={13} /> : <FileAudio size={13} />}
                  {formatMinutes(source.duration || note.audioDuration)}
                </span>
              </>
            ) : (
              <>
                <span className="text-ink-300">·</span>
                <span className="inline-flex items-center gap-1">
                  <Clock size={13} />
                  {formatMinutes(note.audioDuration)}
                </span>
              </>
            )}
          </p>

          <p className="mt-2.5 line-clamp-2 text-[13.5px] leading-6 text-ink-600">{note.summary}</p>

          <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[12px] text-ink-400">
            <span>{s.knowledge} 个知识点</span>
            <span>{s.formulas} 条公式</span>
            <span>{s.examples} 道例题</span>
            <span>{s.pitfalls} 个易错点</span>
          </div>
        </div>
      </div>

      <div className="mt-4 flex items-center justify-end gap-1.5 border-t border-line pt-3">
        {confirmingDelete ? (
          <div className="flex w-full items-center justify-between gap-3">
            <span className="text-[13px] text-rose-600">删除后将从本机列表移除，确认删除这份笔记？</span>
            <span className="flex gap-1.5">
              <button
                type="button"
                onClick={onCancelDelete}
                className="h-8 rounded-lg px-3 text-[13px] font-medium text-ink-600 hover:bg-ink-100"
              >
                取消
              </button>
              <button
                type="button"
                onClick={() => onDelete?.(note.id)}
                className="h-8 rounded-lg bg-rose-600 px-3 text-[13px] font-medium text-white hover:bg-rose-700"
              >
                确认删除
              </button>
            </span>
          </div>
        ) : (
          <>
            {onExport ? (
              <ActionIcon label="下载 PDF" onClick={() => onExport(note.id)}>
                <Download size={15} />
              </ActionIcon>
            ) : null}
            {onDelete ? (
              <ActionIcon label="删除" danger onClick={() => onAskDelete?.(note.id)}>
                <Trash2 size={15} />
              </ActionIcon>
            ) : null}
            <Link
              to={`/notes/${note.id}`}
              className={cn(
                'inline-flex h-8 items-center gap-1.5 rounded-lg px-3 text-[13px] font-medium',
                'bg-brand-50 text-brand-700 hover:bg-brand-100',
              )}
            >
              <Eye size={15} />
              查看笔记
            </Link>
          </>
        )}
      </div>
    </article>
  )
}

function ActionIcon({
  children,
  label,
  onClick,
  danger,
}: {
  children: ReactNode
  label: string
  onClick: () => void
  danger?: boolean
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={label}
      aria-label={label}
      className={
        danger
          ? 'inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[13px] font-medium text-ink-500 hover:bg-rose-50 hover:text-rose-600'
          : 'inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[13px] font-medium text-ink-500 hover:bg-ink-100 hover:text-ink-800'
      }
    >
      {children}
      <span className="hidden sm:inline">{label}</span>
    </button>
  )
}
