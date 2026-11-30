import { useMemo, useState, type ReactNode } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { LayoutGrid, List, NotebookPen, Search, SlidersHorizontal, UploadCloud, X } from 'lucide-react'
import { NoteCard } from '../components/notes/NoteCard'
import { ButtonLink } from '../components/ui/Button'
import { Card, CourseAvatar } from '../components/ui/Card'
import { EmptyState } from '../components/ui/EmptyState'
import { mockCourses } from '../data/mockCourses'
import { useNotes } from '../hooks/useNotes'
import { useToast } from '../hooks/useToast'
import { usingMockApi } from '../services/aiService'
import { storage } from '../services/storageService'
import { noteStats } from '../utils/note'
import { cn } from '../utils/cn'

export function NotesPage() {
  const navigate = useNavigate()
  const toast = useToast()
  const [params] = useSearchParams()
  const [keyword, setKeyword] = useState('')
  const [courseId, setCourseId] = useState(() => params.get('course') ?? 'all')
  const [grouped, setGrouped] = useState(false)
  const [confirmId, setConfirmId] = useState<string | null>(null)
  const { notes, filtered, grouped: groupedByCourse, remove } = useNotes({ keyword, courseId })

  const accentOf = useMemo(
    () => (id: string) => mockCourses.find((c) => c.id === id)?.accent ?? 'blue',
    [],
  )

  const chips = useMemo(() => {
    const counts = new Map<string, { name: string; count: number }>()
    for (const n of notes) {
      const cur = counts.get(n.courseId) ?? { name: n.courseName, count: 0 }
      cur.count += 1
      counts.set(n.courseId, cur)
    }
    return Array.from(counts, ([id, { name, count }]) => ({
      id,
      name: mockCourses.find((c) => c.id === id)?.name ?? name,
      count,
    }))
  }, [notes])

  const totalKnowledge = useMemo(
    () => filtered.reduce((sum, n) => sum + noteStats(n).knowledge, 0),
    [filtered],
  )

  const handleDelete = (id: string) => {
    remove(id)
    setConfirmId(null)
    toast.push('笔记已删除', 'success')
  }

  const handleExport = (id: string) => {
    const n = storage.getNote(id)
    if (!n) return
    toast.push('正在准备 PDF，请在打印面板选择「另存为 PDF」', 'info')
    navigate(`/notes/${id}?print=1`)
  }

  return (
    <div className="mx-auto max-w-[1180px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-ink-900 sm:text-[26px]">
            我的笔记
          </h1>
          <p className="mt-2 text-[13.5px] text-ink-500">
            {`共 ${notes.length} 份笔记 · ${totalKnowledge} 个知识点，${
              usingMockApi ? '演示数据保存在本机浏览器' : '真实笔记已写入后端 SQLite'
            }`}
          </p>
        </div>
        <ButtonLink to="/upload" icon={<UploadCloud size={17} />}>
          上传课堂
        </ButtonLink>
      </div>

      {/* 搜索与筛选 */}
      <Card className="mt-5 p-3 sm:p-4">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
          <div className="relative flex-1">
            <Search
              size={16}
              className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-ink-400"
            />
            <input
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              placeholder="搜索笔记标题、课程、知识点关键词…"
              className="h-10 w-full rounded-lg border border-line bg-ink-50/60 pr-9 pl-9 text-[14px] text-ink-800 outline-none transition-colors placeholder:text-ink-400 focus:border-brand-500 focus:bg-white focus:ring-2 focus:ring-brand-500/15"
            />
            {keyword ? (
              <button
                type="button"
                onClick={() => setKeyword('')}
                aria-label="清空搜索"
                className="absolute top-1/2 right-2.5 -translate-y-1/2 text-ink-400 hover:text-ink-700"
              >
                <X size={15} />
              </button>
            ) : null}
          </div>
          <div className="flex items-center gap-2">
            <SlidersHorizontal size={15} className="shrink-0 text-ink-400" />
            <div className="flex gap-1.5 overflow-x-auto">
              <Chip active={courseId === 'all'} onClick={() => setCourseId('all')}>
                全部 {notes.length}
              </Chip>
              {chips.map((c) => (
                <Chip key={c.id} active={courseId === c.id} onClick={() => setCourseId(c.id)}>
                  {c.name} {c.count}
                </Chip>
              ))}
            </div>
          </div>
          <div className="flex shrink-0 gap-0.5 rounded-lg bg-ink-100 p-0.5">
            <ViewButton active={!grouped} onClick={() => setGrouped(false)} label="按时间">
              <List size={15} />
            </ViewButton>
            <ViewButton active={grouped} onClick={() => setGrouped(true)} label="按课程">
              <LayoutGrid size={15} />
            </ViewButton>
          </div>
        </div>
      </Card>

      {filtered.length === 0 ? (
        <div className="mt-5">
          <EmptyState
            icon={<NotebookPen size={22} />}
            title={notes.length ? '没有匹配的笔记' : '还没有笔记'}
            desc={
              notes.length
                ? '换个关键词，或清除课程筛选后再试。'
                : '上传一段课堂录音，ApocNote 会自动整理成结构化笔记。'
            }
            action={
              notes.length ? (
                <ButtonLink
                  to="/notes"
                  variant="outline"
                  onClick={() => {
                    setKeyword('')
                    setCourseId('all')
                  }}
                >
                  清除筛选
                </ButtonLink>
              ) : (
                <ButtonLink to="/upload" icon={<UploadCloud size={16} />}>
                  上传第一节课
                </ButtonLink>
              )
            }
          />
        </div>
      ) : grouped ? (
        <div className="mt-5 space-y-7">
          {groupedByCourse.map(({ courseName, items }) => (
            <section key={courseName}>
              <div className="mb-3 flex items-center gap-2.5">
                <CourseAvatar name={courseName} accent={accentOf(items[0].courseId)} size="sm" />
                <h2 className="text-[15px] font-semibold text-ink-900">{courseName}</h2>
                <span className="text-[12.5px] text-ink-400">{items.length} 份</span>
              </div>
              <div className="space-y-3">
                {items.map((n) => (
                  <NoteCard
                    key={n.id}
                    note={n}
                    accent={accentOf(n.courseId)}
                    onDelete={handleDelete}
                    onExport={handleExport}
                    confirmingDelete={confirmId === n.id}
                    onAskDelete={setConfirmId}
                    onCancelDelete={() => setConfirmId(null)}
                  />
                ))}
              </div>
            </section>
          ))}
        </div>
      ) : (
        <div className="mt-5 space-y-3">
          {filtered.map((n) => (
            <NoteCard
              key={n.id}
              note={n}
              accent={accentOf(n.courseId)}
              onDelete={handleDelete}
              onExport={handleExport}
              confirmingDelete={confirmId === n.id}
              onAskDelete={setConfirmId}
              onCancelDelete={() => setConfirmId(null)}
            />
          ))}
        </div>
      )}
    </div>
  )
}

function Chip({
  children,
  active,
  onClick,
}: {
  children: ReactNode
  active: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        'shrink-0 rounded-full px-3 py-1.5 text-[12.5px] font-medium whitespace-nowrap transition-colors',
        active
          ? 'bg-brand-700 text-white'
          : 'bg-ink-100 text-ink-600 hover:bg-ink-200',
      )}
    >
      {children}
    </button>
  )
}

function ViewButton({
  children,
  active,
  onClick,
  label,
}: {
  children: ReactNode
  active: boolean
  onClick: () => void
  label: string
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={label}
      className={cn(
        'inline-flex items-center gap-1.5 rounded-[6px] px-2.5 py-1.5 text-[12.5px] font-medium transition-colors',
        active ? 'bg-white text-ink-900 shadow-sm' : 'text-ink-500 hover:text-ink-800',
      )}
    >
      {children}
      <span className="hidden sm:inline">{label}</span>
    </button>
  )
}
