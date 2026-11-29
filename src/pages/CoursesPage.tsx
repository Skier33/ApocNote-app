import { useMemo, useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  BookOpenCheck,
  CalendarClock,
  GraduationCap,
  ListChecks,
  NotebookPen,
  UploadCloud,
} from 'lucide-react'
import { ButtonLink } from '../components/ui/Button'
import { Card, CourseAvatar } from '../components/ui/Card'
import { EmptyState } from '../components/ui/EmptyState'
import { storage } from '../services/storageService'
import { usingMockApi } from '../services/aiService'
import type { ClassNote, Course } from '../types'
import { formatDate } from '../utils/format'
import { noteStats } from '../utils/note'
import { cn } from '../utils/cn'

interface CourseStat {
  course: Course
  notes: ClassNote[]
  knowledge: number
  questions: number
  lastUsed: number
}

/** 课程列表由本地笔记反向聚合：自定义课程名也会自动生成一门课 */
function buildStats(): CourseStat[] {
  const notes = storage.getNotes()
  const questions = storage.getQuestions()
  const courses = storage.getCourses()
  const real = !usingMockApi
  const countQuestions = (mine: ClassNote[]) =>
    real
      ? mine.reduce((sum, n) => sum + (n.classQuestions?.length ?? 0), 0)
      : questions.filter((q) => mine.some((n) => n.id === q.noteId)).length

  const known: CourseStat[] = courses.map((course) => {
    const mine = notes.filter((n) => n.courseId === course.id)
    return {
      course,
      notes: mine,
      knowledge: mine.reduce((s, n) => s + noteStats(n).knowledge, 0),
      questions: countQuestions(mine),
      lastUsed: mine.reduce((s, n) => Math.max(s, n.updatedAt), 0),
    }
  })

  const covered = new Set(courses.map((c) => c.id))
  const extras = new Map<string, ClassNote[]>()
  for (const n of notes) {
    if (covered.has(n.courseId)) continue
    const list = extras.get(n.courseId) ?? []
    list.push(n)
    extras.set(n.courseId, list)
  }

  const generated: CourseStat[] = Array.from(extras, ([id, mine]) => {
    const head = mine[0]
    const course: Course = {
      id,
      name: head.courseName,
      teacher: head.teacher || '自建课程',
      code: '课堂归档',
      accent: 'cyan',
      lessonCount: mine.length,
      category: '自建课程',
    }
    return {
      course,
      notes: mine,
      knowledge: mine.reduce((s, n) => s + noteStats(n).knowledge, 0),
      questions: countQuestions(mine),
      lastUsed: mine.reduce((s, n) => Math.max(s, n.updatedAt), 0),
    }
  })

  return [...known, ...generated]
    .filter((s) => !real || s.notes.length > 0)
    .sort((a, b) => b.lastUsed - a.lastUsed)
}

export function CoursesPage() {
  const navigate = useNavigate()
  const real = !usingMockApi
  const [stats] = useState(buildStats)
  const [category, setCategory] = useState('全部')

  const categories = useMemo(() => {
    const set = new Set<string>()
    for (const s of stats) set.add(s.course.category)
    return ['全部', ...Array.from(set)]
  }, [stats])

  const visible = useMemo(
    () => (category === '全部' ? stats : stats.filter((s) => s.course.category === category)),
    [stats, category],
  )

  const totals = useMemo(
    () => ({
      courses: stats.length,
      notes: stats.reduce((s, c) => s + c.notes.length, 0),
      knowledge: stats.reduce((s, c) => s + c.knowledge, 0),
    }),
    [stats],
  )

  return (
    <div className="mx-auto max-w-[1180px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-ink-900 sm:text-[26px]">
            我的课程
          </h1>
          <p className="mt-2 text-[13.5px] text-ink-500">
            {totals.courses} 门课程 · {totals.notes} 份笔记 · {totals.knowledge} 个知识点
          </p>
        </div>
        <ButtonLink to="/upload" icon={<UploadCloud size={17} />}>
          上传课堂
        </ButtonLink>
      </div>

      <div className="mt-5 flex gap-1.5 overflow-x-auto">
        {categories.map((c) => (
          <button
            key={c}
            type="button"
            onClick={() => setCategory(c)}
            className={cn(
              'shrink-0 rounded-full px-3.5 py-1.5 text-[12.5px] font-medium transition-colors',
              category === c ? 'bg-brand-700 text-white' : 'bg-white text-ink-600 ring-1 ring-line hover:bg-ink-50',
            )}
          >
            {c}
          </button>
        ))}
      </div>

      {visible.length === 0 ? (
        <div className="mt-5">
          <EmptyState
            icon={<GraduationCap size={22} />}
            title="还没有课程"
            desc="上传课堂录音并填写课程名称后，课程会自动出现在这里。"
            action={
              <ButtonLink to="/upload" icon={<UploadCloud size={16} />}>
                上传第一节课
              </ButtonLink>
            }
          />
        </div>
      ) : (
        <div className="mt-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {visible.map(({ course, notes, knowledge, questions, lastUsed }) => {
            const latest = notes[0]
            return (
              <Card key={course.id} className="flex flex-col p-4 hover:shadow-lift">
                <div className="flex items-start gap-3">
                  <CourseAvatar name={course.name} accent={course.accent} size="lg" />
                  <div className="min-w-0 flex-1">
                    <h2 className="truncate text-[15.5px] font-semibold text-ink-900">
                      {course.name}
                    </h2>
                    <p className="mt-1 truncate text-[12.5px] text-ink-500">
                      {course.teacher} · {course.code}
                    </p>
                  </div>
                  <span className="shrink-0 rounded-md bg-ink-100 px-2 py-1 text-[11.5px] font-medium text-ink-600">
                    {course.category}
                  </span>
                </div>

                <dl className="mt-4 grid grid-cols-3 gap-2 rounded-lg bg-ink-50 px-3 py-2.5">
                  <Readout icon={<NotebookPen size={13} />} label="笔记" value={notes.length} />
                  <Readout icon={<BookOpenCheck size={13} />} label="知识点" value={knowledge} />
                  <Readout icon={<ListChecks size={13} />} label="题目" value={questions} />
                </dl>

                <div className="mt-3 flex-1">
                  {latest ? (
                    <Link
                      to={`/notes/${latest.id}`}
                      className="group flex items-start gap-2 rounded-lg border border-dashed border-line px-3 py-2.5 transition-colors hover:border-brand-300 hover:bg-brand-50/40"
                    >
                      <CalendarClock
                        size={15}
                        className="mt-0.5 shrink-0 text-ink-400 group-hover:text-brand-600"
                      />
                      <span className="min-w-0">
                        <span className="block truncate text-[13px] font-medium text-ink-800">
                          最近：{latest.title}
                        </span>
                        <span className="mt-0.5 block text-[11.5px] text-ink-400">
                          {formatDate(latest.lessonDate)} · 已生成 {notes.length} 讲 / 计划{' '}
                          {course.lessonCount} 讲
                        </span>
                      </span>
                    </Link>
                  ) : (
                    <p className="rounded-lg border border-dashed border-line px-3 py-2.5 text-[12.5px] text-ink-400">
                      还没有笔记，上传这节课的录音即可生成
                    </p>
                  )}
                </div>

                <div className="mt-4 flex items-center gap-2 border-t border-line pt-3">
                  <button
                    type="button"
                    onClick={() => navigate(`/notes?course=${course.id}`)}
                    className="inline-flex items-center gap-1 text-[13px] font-medium text-brand-700 hover:text-brand-800"
                  >
                    查看笔记
                    <ArrowRight size={14} />
                  </button>
                  {latest ? (
                    <button
                      type="button"
                      onClick={() =>
                        navigate(
                          real ? `/notes/${latest.id}` : `/questions?note=${latest.id}`,
                        )
                      }
                      className="ml-auto inline-flex items-center gap-1 text-[13px] font-medium text-ink-600 hover:text-ink-900"
                    >
                      <ListChecks size={14} />
                      {real ? '看课堂题目' : '练一练'}
                    </button>
                  ) : null}
                  {lastUsed ? (
                    <span className="text-[11.5px] text-ink-400">{formatDate(lastUsed)}</span>
                  ) : null}
                </div>
              </Card>
            )
          })}
        </div>
      )}
    </div>
  )
}

function Readout({
  icon,
  label,
  value,
}: {
  icon: ReactNode
  label: string
  value: number
}) {
  return (
    <div>
      <p className="flex items-center gap-1 text-[11.5px] text-ink-500">
        {icon}
        {label}
      </p>
      <p className="mt-0.5 text-[16px] font-semibold text-ink-900 tabular-nums">{value}</p>
    </div>
  )
}
