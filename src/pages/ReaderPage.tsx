import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  ArrowLeft,
  BookOpenCheck,
  CalendarDays,
  ChevronDown,
  Clock4,
  Download,
  FileAudio,
  GraduationCap,
  Info,
  Lightbulb,
  ListChecks,
  Loader2,
  NotebookPen,
  Pencil,
  Save,
  Sigma,
  TriangleAlert,
  User,
  X,
} from 'lucide-react'
import { BlockRenderer } from '../components/reader/BlockRenderer'
import { ClassQuestionList } from '../components/reader/ClassQuestionList'
import { NoteToc } from '../components/reader/NoteToc'
import { StyleSwitcher } from '../components/reader/StyleSwitcher'
import { Badge } from '../components/ui/Badge'
import { Button, ButtonLink } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { useScrollSpy } from '../hooks/useScrollSpy'
import { useToast } from '../hooks/useToast'
import { aiService, usingMockApi } from '../services/aiService'
import { exportNoteAsPdf } from '../services/exportService'
import { storage } from '../services/storageService'
import type { ClassNote, Formula, NoteMode, NoteStyle } from '../types'
import { formatClock, formatMinutes } from '../utils/format'
import { allFormulas, buildOutline, noteStats, projectNote } from '../utils/note'
import { styleThemes } from '../utils/noteStyle'
import { cn } from '../utils/cn'

export function ReaderPage() {
  const { noteId = '' } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const toast = useToast()
  const canRemoteRead = !usingMockApi && Boolean(aiService.getNote)
  const [note, setNote] = useState<ClassNote | null>(() => storage.getNote(noteId) ?? null)
  const [loadedId, setLoadedId] = useState(noteId)
  const [remoteLoading, setRemoteLoading] = useState(
    () => canRemoteRead && !storage.getNote(noteId),
  )
  const [editing, setEditing] = useState(false)
  const [saving, setSaving] = useState(false)
  const [draft, setDraft] = useState({ title: '', summary: '', takeaways: '' })

  /* 路由参数变化时在渲染期重置本地状态（React 官方推荐的状态调整方式） */
  if (loadedId !== noteId) {
    const local = storage.getNote(noteId) ?? null
    setLoadedId(noteId)
    setNote(local)
    setRemoteLoading(canRemoteRead && !local)
    setEditing(false)
  }

  /**
   * 先读 LocalStorage；本地没有（换浏览器 / 清过缓存）时再从真实后端补读，
   * 后端就是 SQLite，读到即写回本地，避免只靠浏览器存储证明持久化。
   */
  useEffect(() => {
    if (!remoteLoading) return
    let alive = true
    aiService
      .getNote!(noteId)
      .then((remote) => {
        if (!alive) return
        storage.upsertNote(remote)
        setNote(remote)
      })
      .catch(() => {
        /* 读取失败保持「笔记不存在」提示，绝不伪造正文 */
      })
      .finally(() => {
        if (alive) setRemoteLoading(false)
      })
    return () => {
      alive = false
    }
  }, [noteId, remoteLoading])

  /** 本次会话内的排版覆盖：切换风格立即生效，同时写回笔记与偏好 */
  const [layout, setLayout] = useState<{ id: string; style: NoteStyle; mode: NoteMode } | null>(
    null,
  )
  const [tocOpen, setTocOpen] = useState(false)
  const style = layout?.id === noteId ? layout.style : (note?.style ?? 'standard')
  const mode = layout?.id === noteId ? layout.mode : (note?.mode ?? 'detailed')

  const applyLayout = (patch: { style?: NoteStyle; mode?: NoteMode }) => {
    if (!note) return
    const nextStyle = patch.style ?? style
    const nextMode = patch.mode ?? mode
    setLayout({ id: noteId, style: nextStyle, mode: nextMode })
    if (patch.style) storage.saveSettings({ style: patch.style })
    if (patch.mode) storage.saveSettings({ mode: patch.mode })
    const updated = { ...note, style: nextStyle, mode: nextMode, updatedAt: Date.now() }
    storage.upsertNote(updated)
    setNote(updated)
  }

  const beginEdit = () => {
    if (!note) return
    setDraft({
      title: note.title,
      summary: note.summary,
      takeaways: (note.keyTakeaways ?? []).join('\n'),
    })
    setEditing(true)
  }

  /** 真实模式走 PATCH /notes/{id} 落库；Mock 模式只更新本地。失败时保留编辑态，不假装保存成功 */
  const saveEdit = async () => {
    if (!note || saving) return
    const title = draft.title.trim()
    const summary = draft.summary.trim()
    if (!title || !summary) {
      toast.push('标题和摘要不能为空', 'error')
      return
    }
    const patch = {
      title,
      summary,
      keyTakeaways: draft.takeaways
        .split('\n')
        .map((line) => line.trim())
        .filter(Boolean),
    }
    setSaving(true)
    try {
      const saved =
        !usingMockApi && aiService.updateNote
          ? await aiService.updateNote(note.id, patch)
          : { ...note, ...patch, updatedAt: Date.now() }
      storage.upsertNote(saved)
      setNote(saved)
      setEditing(false)
      toast.push('笔记已保存', 'success')
    } catch (err) {
      toast.push((err as Error)?.message ?? '保存失败，请重试', 'error')
    } finally {
      setSaving(false)
    }
  }

  const theme = styleThemes[style]
  const view = useMemo(() => (note ? projectNote(note, mode) : null), [note, mode])
  /** 课堂题目只在识别到结果时出现，没题就不进目录、不渲染模块 */
  const classQuestions = useMemo(() => note?.classQuestions ?? [], [note])
  const outline = useMemo(() => {
    if (!view) return []
    const items = buildOutline(view)
    if (classQuestions.length) {
      items.push({ id: 'kn-class-questions', title: '课堂例题与习题', marks: [] })
    }
    return items
  }, [view, classQuestions])
  const formulaMap = useMemo(
    () => new Map<string, Formula>(view ? allFormulas(view).map((f) => [f.id, f]) : []),
    [view],
  )
  const active = useScrollSpy(outline.map((o) => o.id))
  const stats = useMemo(() => (view ? noteStats(view) : null), [view])
  const printedKey = useRef<string | null>(null)

  /* 从「我的笔记」点下载 PDF 进来时（?print=1），渲染完成后自动唤起打印面板 */
  useEffect(() => {
    const key = `${noteId}:${params.get('print') ?? ''}`
    if (params.get('print') !== '1' || !note || printedKey.current === key) return
    printedKey.current = key
    window.setTimeout(() => exportNoteAsPdf({ ...note, style, mode }), 500)
  }, [noteId, params, note, style, mode])

  const jump = (id: string) => {
    setTocOpen(false)
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  if (!note || !view || !stats) {
    if (remoteLoading) {
      return (
        <div className="mx-auto max-w-2xl px-4 py-16 text-center sm:px-6">
          <span className="mx-auto grid size-12 place-items-center rounded-xl bg-brand-50 text-brand-600">
            <Loader2 size={22} className="animate-spin" />
          </span>
          <h1 className="mt-4 text-[20px] font-semibold text-ink-900">正在从服务器读取笔记</h1>
          <p className="mt-2 text-[13.5px] text-ink-500">
            本地没有这份笔记的缓存，正在按笔记编号从后端 SQLite 恢复。
          </p>
        </div>
      )
    }
    return (
      <div className="mx-auto max-w-2xl px-4 py-16 text-center sm:px-6">
        <span className="mx-auto grid size-12 place-items-center rounded-xl bg-ink-100 text-ink-400">
          <Info size={22} />
        </span>
        <h1 className="mt-4 text-[20px] font-semibold text-ink-900">笔记不存在或已被删除</h1>
        <p className="mt-2 text-[13.5px] text-ink-500">返回列表选择其他笔记。</p>
        <ButtonLink to="/notes" className="mt-5" icon={<ArrowLeft size={16} />}>
          返回我的笔记
        </ButtonLink>
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-[1240px] px-4 py-5 sm:px-6 sm:py-7 lg:px-8">
      {/* 工具条 */}
      <div className="kn-no-print sticky top-0 z-20 -mx-4 mb-5 border-b border-line bg-canvas/90 px-4 py-3 backdrop-blur sm:-mx-6 sm:px-6 lg:-mx-8 lg:px-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <Link
              to="/notes"
              aria-label="返回我的笔记"
              className="grid size-9 shrink-0 place-items-center rounded-lg border border-line bg-white text-ink-500 hover:text-brand-700"
            >
              <ArrowLeft size={17} />
            </Link>
            <div className="min-w-0">
              <p className="truncate text-[14px] font-semibold text-ink-900">{note.title}</p>
              <p className="truncate text-[12px] text-ink-500">{note.courseName}</p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <StyleSwitcher
              style={style}
              mode={mode}
              onStyle={(s) => applyLayout({ style: s })}
              onMode={(m) => applyLayout({ mode: m })}
            />
            <Button
              variant="outline"
              size="sm"
              icon={<Pencil size={15} />}
              onClick={beginEdit}
              disabled={!note}
            >
              编辑
            </Button>
            {usingMockApi ? (
              <ButtonLink
                to={`/questions?note=${note.id}`}
                variant="outline"
                size="sm"
                icon={<ListChecks size={15} />}
              >
                生成题目
              </ButtonLink>
            ) : (
              <Button
                variant="outline"
                size="sm"
                icon={<ListChecks size={15} />}
                onClick={() =>
                  document
                    .getElementById('kn-class-questions')
                    ?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                }
              >
                课堂题目
              </Button>
            )}
            <Button
              size="sm"
              icon={<Download size={15} />}
              onClick={() => {
                toast.push('已打开打印面板，选择「另存为 PDF」', 'info')
                exportNoteAsPdf({ ...note, style, mode })
              }}
            >
              下载 PDF
            </Button>
          </div>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-[232px_minmax(0,1fr)]">
        {/* 桌面端目录 */}
        <aside className="kn-no-print hidden lg:block">
          <div className="sticky top-[104px] max-h-[calc(100vh-130px)] overflow-y-auto pr-1">
            <NoteToc items={outline} active={active} onJump={jump} theme={styleThemes.standard} />
            <div className="mt-5 rounded-xl border border-line bg-white p-3.5">
              <p className="text-[12px] font-semibold text-ink-700">这份笔记的数据</p>
              <ul className="mt-2 space-y-1.5 text-[12px] text-ink-500">
                <li className="flex justify-between">
                  <span>知识点</span>
                  <span className="font-medium text-ink-800 tabular-nums">{stats.knowledge}</span>
                </li>
                <li className="flex justify-between">
                  <span>公式</span>
                  <span className="font-medium text-ink-800 tabular-nums">{stats.formulas}</span>
                </li>
                <li className="flex justify-between">
                  <span>例题</span>
                  <span className="font-medium text-ink-800 tabular-nums">{stats.examples}</span>
                </li>
                <li className="flex justify-between">
                  <span>易错点</span>
                  <span className="font-medium text-ink-800 tabular-nums">{stats.pitfalls}</span>
                </li>
                {classQuestions.length ? (
                  <li className="flex justify-between">
                    <span>课堂题目</span>
                    <span className="font-medium text-ink-800 tabular-nums">
                      {classQuestions.length}
                    </span>
                  </li>
                ) : null}
                <li className="flex justify-between">
                  <span>整理字数</span>
                  <span className="font-medium text-ink-800 tabular-nums">{stats.chars}</span>
                </li>
              </ul>
            </div>
          </div>
        </aside>

        <div className="min-w-0">
          {/* 移动端目录 */}
          <div className="kn-no-print mb-4 lg:hidden">
            <button
              type="button"
              onClick={() => setTocOpen((v) => !v)}
              className="flex w-full items-center justify-between rounded-xl border border-line bg-white px-4 py-3 text-[14px] font-medium text-ink-800 shadow-card"
            >
              <span className="flex items-center gap-2">
                <NotebookPen size={16} className="text-brand-600" />
                章节目录
                <span className="text-[12px] text-ink-400">{outline.length} 节</span>
              </span>
              <ChevronDown
                size={16}
                className={cn('text-ink-400 transition-transform', tocOpen && 'rotate-180')}
              />
            </button>
            {tocOpen ? (
              <div className="mt-2 rounded-xl border border-line bg-white p-2 shadow-card">
                <NoteToc
                  items={outline}
                  active={active}
                  onJump={jump}
                  theme={styleThemes.standard}
                />
              </div>
            ) : null}
          </div>

          {editing ? (
            <Card className="kn-no-print mb-5 p-4 sm:p-5">
              <div className="flex items-center justify-between gap-3">
                <p className="text-[14.5px] font-semibold text-ink-900">编辑笔记</p>
                <button
                  type="button"
                  aria-label="关闭编辑"
                  onClick={() => setEditing(false)}
                  disabled={saving}
                  className="grid size-8 place-items-center rounded-lg text-ink-400 hover:bg-ink-50 hover:text-ink-700"
                >
                  <X size={16} />
                </button>
              </div>
              <div className="mt-3 space-y-3">
                <label className="block">
                  <span className="mb-1 block text-[12.5px] font-medium text-ink-600">标题</span>
                  <input
                    value={draft.title}
                    onChange={(e) => setDraft((d) => ({ ...d, title: e.target.value }))}
                    className="h-10 w-full rounded-lg border border-line bg-white px-3 text-[14px] text-ink-800 outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-500/15"
                  />
                </label>
                <label className="block">
                  <span className="mb-1 block text-[12.5px] font-medium text-ink-600">课堂摘要</span>
                  <textarea
                    value={draft.summary}
                    onChange={(e) => setDraft((d) => ({ ...d, summary: e.target.value }))}
                    rows={4}
                    className="w-full resize-y rounded-lg border border-line bg-white px-3 py-2 text-[14px] leading-6 text-ink-800 outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-500/15"
                  />
                </label>
                <label className="block">
                  <span className="mb-1 block text-[12.5px] font-medium text-ink-600">
                    本节总结（每行一条）
                  </span>
                  <textarea
                    value={draft.takeaways}
                    onChange={(e) => setDraft((d) => ({ ...d, takeaways: e.target.value }))}
                    rows={4}
                    className="w-full resize-y rounded-lg border border-line bg-white px-3 py-2 text-[14px] leading-6 text-ink-800 outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-500/15"
                  />
                </label>
              </div>
              <div className="mt-3 flex justify-end gap-2">
                <Button variant="ghost" onClick={() => setEditing(false)} disabled={saving}>
                  取消
                </Button>
                <Button loading={saving} icon={<Save size={15} />} onClick={() => void saveEdit()}>
                  保存
                </Button>
              </div>
            </Card>
          ) : null}

          {/* 纸张 */}
          <article
            data-style={style}
            className={cn('kn-print-area', theme.sheetPad, theme.sheet, theme.base)}
          >
            <header className="pb-6">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="brand">{note.courseName}</Badge>
                <Badge tone="neutral">{note.chapterLabel}</Badge>
                {mode === 'concise' ? <Badge tone="warn">简洁笔记</Badge> : null}
              </div>
              <h1 className={cn('mt-3.5', theme.title)}>{note.title}</h1>
              <p className={theme.subtitle}>
                ApocNote 依据 {formatMinutes(note.audioDuration)} 课堂录音自动整理
              </p>
              <div className={cn('mt-4 flex flex-wrap items-center gap-x-4 gap-y-2', theme.meta)}>
                <span className="inline-flex items-center gap-1.5">
                  <User size={13} />
                  {note.teacher}
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <CalendarDays size={13} />
                  {note.lessonDate}
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <Clock4 size={13} />
                  {formatClock(note.audioDuration)}
                </span>
                {note.source ? (
                  <span className="inline-flex items-center gap-1.5">
                    <FileAudio size={13} />
                    {note.source.name}
                  </span>
                ) : null}
              </div>

              <div className={cn('mt-5 rounded-xl border border-line bg-ink-50/70 p-4', theme.base)}>
                <p className="flex items-center gap-2 text-[13px] font-semibold text-ink-700">
                  <BookOpenCheck size={15} className="text-brand-600" />
                  课堂摘要
                </p>
                <p className={cn('mt-2 leading-7', theme.p)}>{note.summary}</p>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {note.keywords.map((k) => (
                    <span key={k} className={theme.chip}>
                      {k}
                    </span>
                  ))}
                </div>
              </div>
            </header>

            {view.chapters.map((ch, ci) => (
              <section
                key={ch.id}
                id={ch.id}
                className={cn('kn-scroll pt-7', theme.divider, ci > 0 && 'mt-7')}
              >
                <h2 className={theme.h2}>
                  <span className="mr-2 text-[13px] font-normal opacity-60 tabular-nums">
                    {String(ci + 1).padStart(2, '0')}
                  </span>
                  {ch.title}
                  {ch.minutes ? (
                    <span className="ml-2 text-[12px] font-normal opacity-50">
                      ≈ {ch.minutes} 分钟
                    </span>
                  ) : null}
                </h2>
                <div className={cn('mt-5', theme.sectionGap)}>
                  {ch.blocks.map((block) => (
                    <BlockRenderer
                      key={block.id}
                      block={block}
                      theme={theme}
                      formulas={formulaMap}
                      index={ci}
                    />
                  ))}
                </div>
              </section>
            ))}

            {/* 本节总结 */}
            <section id="kn-takeaways" className={cn('kn-scroll mt-8 pt-7', theme.divider)}>
              <h2 className={theme.h2}>
                <Lightbulb size={16} className="mr-1 text-brand-500" />
                本节总结
              </h2>
              <ul className={cn('mt-4 space-y-2.5')}>
                {note.keyTakeaways.map((k, i) => (
                  <li key={i} className={theme.keyPoint}>
                    <span className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-md bg-brand-600 text-[11px] font-bold text-white">
                      {i + 1}
                    </span>
                    <span className={cn(theme.p, 'flex-1')}>{k}</span>
                  </li>
                ))}
              </ul>
              {note.homework?.length ? (
                <div className={cn('mt-5', theme.callout.note)}>
                  <p className="flex items-center gap-2 text-[13.5px] font-semibold text-ink-800">
                    <GraduationCap size={15} className="shrink-0" />
                    课后作业
                  </p>
                  <ol className="mt-2 space-y-1.5 text-[14px] leading-7">
                    {note.homework.map((h, i) => (
                      <li key={i}>
                        {i + 1}. {h}
                      </li>
                    ))}
                  </ol>
                </div>
              ) : null}
            </section>

            {classQuestions.length ? (
              <ClassQuestionList questions={classQuestions} theme={theme} />
            ) : null}

            <footer
              className={cn(
                'mt-8 flex flex-wrap items-center justify-between gap-3 pt-5 text-[12px]',
                theme.divider,
                theme.meta,
              )}
            >
              <span className="inline-flex items-center gap-1.5">
                <Sigma size={13} />
                {stats.formulas} 条公式 · {stats.examples} 道例题 · {stats.pitfalls} 个易错点
              </span>
              <span className="inline-flex items-center gap-1.5">
                <TriangleAlert size={13} />
                由 ApocNote 生成 · 内容仅用于个人学习复习
              </span>
            </footer>
          </article>

          {/* 下一步 */}
          <Card className="kn-no-print mt-5 flex flex-col items-start justify-between gap-4 p-4 sm:flex-row sm:items-center sm:p-5">
            <div>
              <p className="text-[14.5px] font-semibold text-ink-900">
                {usingMockApi ? '用这份笔记继续练习' : '回看这节课的课堂题目'}
              </p>
              <p className="mt-1 text-[12.5px] text-ink-500">
                {usingMockApi
                  ? `AI 会根据本节的 ${stats.knowledge} 个知识点与 ${stats.pitfalls} 个易错点出题。`
                  : classQuestions.length
                    ? `本课从录音中识别出 ${classQuestions.length} 道题目，含时间点、答案与转录依据。`
                    : '本节课没有识别到老师明确讲到的题目，不会凭空补题。'}
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {usingMockApi ? (
                <ButtonLink to={`/questions?note=${note.id}`} variant="outline" icon={<ListChecks size={16} />}>
                  去智能题库
                </ButtonLink>
              ) : (
                <Button
                  variant="outline"
                  icon={<ListChecks size={16} />}
                  onClick={() =>
                    document
                      .getElementById('kn-class-questions')
                      ?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                  }
                >
                  查看课堂题目
                </Button>
              )}
              <Button icon={<NotebookPen size={16} />} onClick={() => navigate('/upload')}>
                上传下一节课
              </Button>
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}
