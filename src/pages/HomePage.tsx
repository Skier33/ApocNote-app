import { useMemo, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowRight,
  BookOpenCheck,
  Clock4,
  ListChecks,
  NotebookPen,
  Sigma,
  Sparkles,
  UploadCloud,
} from 'lucide-react'
import { NoteRow } from '../components/home/NoteRow'
import { StatCard } from '../components/home/StatCard'
import { ButtonLink } from '../components/ui/Button'
import { Card, CourseAvatar, SectionHeading } from '../components/ui/Card'
import { EmptyState } from '../components/ui/EmptyState'
import { mockCourses } from '../data/mockCourses'
import { useBackendHealth } from '../hooks/useBackendHealth'
import { useNotes } from '../hooks/useNotes'
import { usingMockApi } from '../services/aiService'
import { backendAiName } from '../services/healthService'
import { storage } from '../services/storageService'
import { fromNow } from '../utils/format'
import { noteStats } from '../utils/note'

export function HomePage() {
  const { notes } = useNotes()
  const real = !usingMockApi
  const health = useBackendHealth()
  const aiName = backendAiName(health)
  const [today] = useState(() => new Date())

  const stats = useMemo(() => {
    let knowledge = 0
    let formulas = 0
    let examples = 0
    let seconds = 0
    let classQuestions = 0
    for (const n of notes) {
      const s = noteStats(n)
      knowledge += s.knowledge
      formulas += s.formulas
      examples += s.examples
      seconds += n.audioDuration
      classQuestions += n.classQuestions?.length ?? 0
    }
    return {
      knowledge,
      formulas,
      examples,
      hours: Math.max(0, Math.round((seconds / 3600) * 10) / 10),
      questions: real ? classQuestions : storage.getQuestions().length,
    }
  }, [notes, real])

  /** 近 7 天生成笔记数量柱状图 */
  const week = useMemo(() => {
    const days = Array.from({ length: 7 }, (_, i) => {
      const d = new Date()
      d.setHours(0, 0, 0, 0)
      d.setDate(d.getDate() - (6 - i))
      return { start: d.getTime(), end: d.getTime() + 86400000, label: ['日', '一', '二', '三', '四', '五', '六'][d.getDay()], count: 0 }
    })
    for (const n of notes) {
      const hit = days.find((d) => n.createdAt >= d.start && n.createdAt < d.end)
      if (hit) hit.count += 1
    }
    return days
  }, [notes])
  const weekMax = Math.max(1, ...week.map((d) => d.count))
  const weekTotal = week.reduce((sum, d) => sum + d.count, 0)

  const courseMeta = useMemo(
    () => Object.fromEntries(mockCourses.map((c) => [c.id, c])),
    [],
  )

  const courseSummary = useMemo(() => {
    const map = new Map<string, { lessons: number; knowledge: number; name: string }>()
    for (const n of notes) {
      const cur = map.get(n.courseId) ?? { lessons: 0, knowledge: 0, name: n.courseName }
      cur.lessons += 1
      cur.knowledge += noteStats(n).knowledge
      map.set(n.courseId, cur)
    }
    return Array.from(map, ([id, stat]) => ({
      course:
        courseMeta[id] ??
        ({
          id,
          name: stat.name,
          teacher: '自定义课程',
          code: '自建',
          accent: 'cyan' as const,
          lessonCount: stat.lessons,
          category: '自建课程',
        }),
      lessons: stat.lessons,
      knowledge: stat.knowledge,
    }))
      .filter((c) => !real || c.lessons > 0)
      .sort((a, b) => b.lessons - a.lessons)
  }, [notes, real, courseMeta])

  const recent = notes.slice(0, 5)

  return (
    <div className="mx-auto max-w-[1180px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      {/* 顶部问候 + 主操作 */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-[13px] font-medium text-brand-600">
            {today.getHours() < 12 ? '早上好' : today.getHours() < 18 ? '下午好' : '晚上好'}
            ，今天也来整理课堂知识吧
          </p>
          <h1 className="mt-1.5 text-[24px] font-semibold tracking-tight text-ink-900 sm:text-[28px]">
            让每一堂课，都成为自己的知识资产
          </h1>
          <p className="mt-2 max-w-xl text-[13.5px] leading-6 text-ink-500">
            {real
              ? `把课堂录音或视频交给 ApocNote：音频上传到私有 OSS，视频先由 FFmpeg 提取音轨，再由 Paraformer 转写并由 ${aiName} 整理成可复习的结构化笔记与课堂题目。`
              : '当前为 Mock 演示模式，页面使用本地模拟数据，不会上传音频 / 视频或调用真实云端；配置后端后可切换到真实模式。'}
          </p>
        </div>
        <ButtonLink to="/upload" size="lg" icon={<UploadCloud size={18} />} className="shrink-0">
          上传课堂
        </ButtonLink>
      </div>

      {/* 统计 */}
      <div className="mt-6 grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        <StatCard
          icon={<NotebookPen size={18} />}
          label="已生成笔记"
          value={notes.length}
          unit="份"
          hint={`覆盖 ${courseSummary.filter((c) => c.lessons > 0).length} 门课程`}
        />
        <StatCard
          icon={<BookOpenCheck size={18} />}
          label="整理知识点"
          value={stats.knowledge}
          unit="个"
          tone="violet"
          hint={`含 ${stats.formulas} 条公式、${stats.examples} 道例题`}
        />
        <StatCard
          icon={<Clock4 size={18} />}
          label="课堂音视频时长"
          value={stats.hours}
          unit="小时"
          tone="emerald"
          hint="AI 已完成转写与归纳"
        />
        <StatCard
          icon={<ListChecks size={18} />}
          label={real ? '课堂题目' : '智能题库'}
          value={stats.questions}
          unit="道题"
          tone="amber"
          hint={real ? '从课堂转录中现场识别' : '由笔记知识点自动生成'}
        />
      </div>

      <div className="mt-6 grid gap-5 lg:grid-cols-3">
        {/* 最近学习记录 */}
        <Card className="p-4 sm:p-5 lg:col-span-2">
          <SectionHeading
            title="最近学习记录"
            desc="点击任意一条继续查看笔记"
            action={
              <Link
                to="/notes"
                className="inline-flex items-center gap-1 text-[13px] font-medium text-brand-600 hover:text-brand-700"
              >
                全部笔记
                <ArrowRight size={14} />
              </Link>
            }
          />
          {recent.length ? (
            <div className="space-y-0.5">
              {recent.map((n) => (
                <NoteRow key={n.id} note={n} accent={courseMeta[n.courseId]?.accent} />
              ))}
            </div>
          ) : (
            <EmptyState
              icon={<Sparkles size={22} />}
              title="还没有笔记"
              desc="上传一段课堂录音或视频，ApocNote 会自动整理成结构化笔记。"
              action={
                <ButtonLink to="/upload" icon={<UploadCloud size={16} />}>
                  上传第一节课
                </ButtonLink>
              }
            />
          )}
        </Card>

        {/* 右栏：生成趋势 + 课程 */}
        <div className="space-y-5">
          <Card className="p-4 sm:p-5">
            <SectionHeading title="近 7 天生成量" desc="按笔记创建日期统计" />
            {weekTotal === 0 ? (
              <div className="mt-3 flex h-28 flex-col items-center justify-center rounded-lg bg-ink-50/70 px-4 text-center">
                <p className="text-[12.5px] font-medium text-ink-600">近 7 天还没有生成新笔记</p>
                <p className="mt-1 text-[11.5px] leading-5 text-ink-400">
                  上传一节课后，这里会显示每天的生成量
                </p>
              </div>
            ) : (
              <div className="flex h-28 items-end justify-between gap-2">
                {week.map((d, i) => (
                  <div key={i} className="flex flex-1 flex-col items-center gap-1.5">
                    <span className="text-[11px] font-medium text-ink-400 tabular-nums">
                      {d.count || ''}
                    </span>
                    <div
                      className={
                        d.count
                          ? 'w-full rounded-t-md bg-brand-600 transition-all'
                          : 'w-full rounded-t-md bg-ink-100'
                      }
                      style={{ height: `${Math.max(6, (d.count / weekMax) * 76)}px` }}
                      title={`${d.count} 份笔记`}
                    />
                    <span className="text-[11px] text-ink-400">{d.label}</span>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card className="p-4 sm:p-5">
            <SectionHeading
              title="我的课程"
              action={
                <Link
                  to="/courses"
                  className="inline-flex items-center gap-1 text-[13px] font-medium text-brand-600 hover:text-brand-700"
                >
                  管理
                  <ArrowRight size={14} />
                </Link>
              }
            />
            {courseSummary.length ? (
              <ul className="space-y-3">
                {courseSummary.slice(0, 4).map(({ course, lessons, knowledge }) => (
                  <li key={course.id} className="flex items-center gap-3">
                    <CourseAvatar name={course.name} accent={course.accent} size="sm" />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[13.5px] font-medium text-ink-800">{course.name}</p>
                      <p className="text-[11.5px] text-ink-400">
                        {lessons} 份笔记 · {knowledge} 个知识点
                      </p>
                    </div>
                    <span className="shrink-0 text-[11.5px] text-ink-400">
                      {course.lessonCount} 讲
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-3 rounded-lg bg-ink-50/70 px-3 py-4 text-[12.5px] leading-6 text-ink-500">
                还没有课程。上传一节课后，ApocNote 会按课程名自动归档。
              </p>
            )}
          </Card>
        </div>
      </div>

      {/* 快捷入口 */}
      <div className="mt-5 grid gap-4 sm:grid-cols-2">
        <QuickLink
          to="/questions"
          icon={<ListChecks size={18} />}
          title={real ? '课堂题目' : '智能题库'}
          desc={
            real
              ? `${stats.questions} 道来自真实课堂录音的题目，可在笔记中按时间点回看`
              : `${stats.questions} 道自动生成的选择题、填空题与简答题`
          }
          footer={
            real
              ? '随笔记生成 · 含明确答案与转录依据'
              : `最近更新 ${notes[0] ? fromNow(notes[0].updatedAt) : '—'}`
          }
        />
        <QuickLink
          to="/upload"
          icon={<Sigma size={18} />}
          title="生成新笔记"
          desc={
            real
              ? '上传 MP3 / WAV / M4A 等音频，经真实转写与 AI 整理得到可打印的课堂笔记'
              : '上传 MP3 / WAV / MP4，四步得到一份可打印的课堂笔记（Mock 演示）'
          }
          footer={real ? `私有 OSS · Paraformer 转写 · ${aiName} 整理` : '约 8 分钟课堂 → 1 分钟生成（演示）'}
        />
      </div>
    </div>
  )
}

function QuickLink({
  to,
  icon,
  title,
  desc,
  footer,
}: {
  to: string
  icon: ReactNode
  title: string
  desc: string
  footer: string
}) {
  return (
    <Link
      to={to}
      className="group flex items-start gap-3.5 rounded-xl border border-line bg-white p-4 shadow-card transition-all hover:border-brand-200 hover:shadow-soft sm:p-5"
    >
      <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-brand-50 text-brand-600 transition-colors group-hover:bg-brand-600 group-hover:text-white">
        {icon}
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-1.5 text-[15px] font-semibold text-ink-900">
          {title}
          <ArrowRight
            size={15}
            className="text-ink-300 transition-transform group-hover:translate-x-0.5 group-hover:text-brand-600"
          />
        </span>
        <span className="mt-1 block text-[13px] leading-6 text-ink-500">{desc}</span>
        <span className="mt-2 block text-[11.5px] text-ink-400">{footer}</span>
      </span>
    </Link>
  )
}
