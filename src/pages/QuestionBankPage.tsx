import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ListChecks, RefreshCw, Search, Sparkles, X } from 'lucide-react'
import { QuestionCard } from '../components/questions/QuestionCard'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { EmptyState } from '../components/ui/EmptyState'
import { useToast } from '../hooks/useToast'
import { aiService, usingMockApi } from '../services/aiService'
import { storage } from '../services/storageService'
import type { Question, QuestionType } from '../types'
import { cn } from '../utils/cn'

const TYPES: { id: QuestionType; name: string }[] = [
  { id: 'choice', name: '选择题' },
  { id: 'fill', name: '填空题' },
  { id: 'short', name: '简答题' },
]

const TYPE_NAME: Record<QuestionType, string> = { choice: '选择题', fill: '填空题', short: '简答题' }

const DIFFICULTY: { value: '' | '1' | '2' | '3'; name: string }[] = [
  { value: '', name: '不限难度' },
  { value: '1', name: '基础' },
  { value: '2', name: '中等' },
  { value: '3', name: '较难' },
]

export function QuestionBankPage() {
  const toast = useToast()
  const [params] = useSearchParams()
  const notes = useMemo(() => storage.getNotes(), [])
  const real = !usingMockApi

  const [all, setAll] = useState<Question[]>(() => storage.getQuestions())
  const [noteId, setNoteId] = useState(() => {
    const fromUrl = params.get('note')
    if (fromUrl && notes.some((n) => n.id === fromUrl)) return fromUrl
    return notes[0]?.id ?? ''
  })
  const [types, setTypes] = useState<QuestionType[]>(['choice', 'fill', 'short'])
  const [count, setCount] = useState(6)
  const [difficulty, setDifficulty] = useState<'' | '1' | '2' | '3'>('')
  const [loading, setLoading] = useState(false)
  const [batchIds, setBatchIds] = useState<string[]>([])

  const [filterType, setFilterType] = useState<'all' | QuestionType>('all')
  const [scope, setScope] = useState<'all' | 'batch' | string>('all')
  const [keyword, setKeyword] = useState('')

  const noteTitle = useMemo(
    () => (id: string) => notes.find((n) => n.id === id)?.title ?? '该笔记',
    [notes],
  )

  const stats = useMemo(() => {
    const base = { total: all.length, choice: 0, fill: 0, short: 0 }
    for (const q of all) base[q.type] += 1
    return base
  }, [all])

  const visible = useMemo(() => {
    const kw = keyword.trim().toLowerCase()
    return all.filter((q) => {
      if (filterType !== 'all' && q.type !== filterType) return false
      if (scope === 'batch') {
        if (!batchIds.includes(q.id)) return false
      } else if (scope !== 'all' && q.noteId !== scope) return false
      if (!kw) return true
      return `${q.stem} ${q.knowledgePoint} ${q.courseName ?? ''}`.toLowerCase().includes(kw)
    })
  }, [all, filterType, scope, batchIds, keyword])

  const toggleType = (id: QuestionType) => {
    setTypes((prev) => (prev.includes(id) ? prev.filter((t) => t !== id) : [...prev, id]))
  }

  const regenerate = async () => {
    if (real) {
      toast.push('真实模式下课堂题目随笔记生成，请在笔记阅读页查看', 'info')
      return
    }
    if (!noteId) {
      toast.push('还没有可用于出题的笔记，先去上传一节课', 'error')
      return
    }
    if (types.length === 0) {
      toast.push('至少选择一种题型', 'error')
      return
    }
    setLoading(true)
    try {
      const fresh = await aiService.generateQuestions({
        noteId,
        types,
        count,
        difficulty: difficulty ? (Number(difficulty) as 1 | 2 | 3) : undefined,
      })
      const list = storage.appendQuestions(fresh)
      setAll(list)
      setBatchIds(fresh.map((q) => q.id))
      setScope('batch')
      setFilterType('all')
      toast.push(`已生成 ${fresh.length} 道新题`, 'success')
    } catch (err) {
      toast.push(err instanceof Error ? err.message : '生成失败，请稍后重试', 'error')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="mx-auto max-w-[1180px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-ink-900 sm:text-[26px]">
            智能题库
          </h1>
          <p className="mt-2 text-[13.5px] text-ink-500">
            {real
              ? '真实模式下，课堂题目在生成笔记时从转录中现场识别，随笔记保存在后端；打开任意笔记即可查看。'
              : '根据笔记里的知识点、公式与例题自动出题，含正确答案与解析'}
          </p>
        </div>
        <div className="flex gap-2 text-[12.5px] text-ink-500">
          <span className="rounded-lg bg-white px-3 py-1.5 ring-1 ring-line">
            共 <b className="text-ink-900 tabular-nums">{stats.total}</b> 题
          </span>
          {TYPES.map((t) => (
            <span key={t.id} className="hidden rounded-lg bg-white px-3 py-1.5 ring-1 ring-line sm:inline">
              {TYPE_NAME[t.id]} <b className="text-ink-900 tabular-nums">{stats[t.id]}</b>
            </span>
          ))}
        </div>
      </div>

      <div className="mt-5 grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_330px]">
        {/* 题目列表 */}
        <div className="lg:order-1">
          <Card className="mb-4 p-3 sm:p-4">
            <div className="flex flex-col gap-3 xl:flex-row xl:items-center">
              <div className="relative flex-1">
                <Search
                  size={16}
                  className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-ink-400"
                />
                <input
                  value={keyword}
                  onChange={(e) => setKeyword(e.target.value)}
                  placeholder="搜索题干或考点…"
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
              <div className="flex gap-1.5 overflow-x-auto">
                <FilterChip active={filterType === 'all'} onClick={() => setFilterType('all')}>
                  全部题型
                </FilterChip>
                {TYPES.map((t) => (
                  <FilterChip
                    key={t.id}
                    active={filterType === t.id}
                    onClick={() => setFilterType(t.id)}
                  >
                    {t.name}
                  </FilterChip>
                ))}
              </div>
            </div>
            <p className="mt-2.5 flex flex-wrap items-center gap-2 text-[12.5px] text-ink-500">
              <span>
                当前范围：
                <b className="font-medium text-ink-800">
                  {scope === 'all'
                    ? '全部题目'
                    : scope === 'batch'
                      ? `本次生成（${visible.length} 题）`
                      : `来自「${noteTitle(scope)}」`}
                </b>
              </span>
              {scope !== 'all' ? (
                <button
                  type="button"
                  onClick={() => setScope('all')}
                  className="rounded-md px-2 py-0.5 text-[12px] font-medium text-brand-700 hover:bg-brand-50"
                >
                  查看全部
                </button>
              ) : null}
            </p>
          </Card>

          {visible.length === 0 ? (
            <EmptyState
              icon={<ListChecks size={22} />}
              title={real ? '课堂题目在笔记里' : all.length ? '没有匹配的题目' : '题库还是空的'}
              desc={
                real
                  ? '真实模式不会向题库注入示例题。生成笔记后，打开笔记即可按录音时间点查看从课堂中识别出的题目。'
                  : all.length
                    ? '换个关键词，或把筛选范围调回「全部题目」。'
                    : '在右侧选择一份笔记并点击「重新生成题目」，AI 会按知识点出题。'
              }
            />
          ) : (
            <div className="space-y-3">
              {visible.map((q, i) => (
                <QuestionCard key={q.id} q={q} index={i} />
              ))}
            </div>
          )}
        </div>

        {/* 出题设置 */}
        <div className="lg:order-2 lg:sticky lg:top-[88px]">
          {real ? (
            <Card className="p-4">
              <h2 className="text-[15px] font-semibold text-ink-900">课堂题目</h2>
              <p className="mt-1 text-[12.5px] leading-6 text-ink-500">
                真实模式下，题目来自课堂录音的现场识别，不提供批量生成。打开笔记即可查看题目、时间点与讲解。
              </p>
              <ul className="mt-3 space-y-1.5">
                {notes.slice(0, 5).map((n) => (
                  <li key={n.id}>
                    <Link
                      to={`/notes/${n.id}`}
                      className="flex items-center justify-between gap-3 rounded-lg px-3 py-2 text-[13px] text-ink-700 transition-colors hover:bg-brand-50 hover:text-brand-800"
                    >
                      <span className="truncate">{n.title}</span>
                      <span className="shrink-0 text-[11.5px] text-ink-400">
                        {n.classQuestions?.length ?? 0} 道
                      </span>
                    </Link>
                  </li>
                ))}
                {notes.length === 0 ? (
                  <li className="text-[13px] text-ink-400">还没有笔记</li>
                ) : null}
              </ul>
            </Card>
          ) : (
            <>
          <Card className="p-4">
            <h2 className="text-[15px] font-semibold text-ink-900">AI 出题</h2>
            <p className="mt-1 text-[12.5px] leading-5 text-ink-500">
              选择来源笔记与题型，重新生成一批练习题。
            </p>

            <label className="mt-4 block text-[12.5px] font-medium text-ink-600">来源笔记</label>
            <select
              value={noteId}
              onChange={(e) => setNoteId(e.target.value)}
              className="mt-1.5 h-10 w-full rounded-lg border border-line bg-ink-50/60 px-3 text-[13.5px] text-ink-800 outline-none focus:border-brand-500 focus:bg-white"
            >
              {notes.length === 0 ? <option value="">暂无笔记</option> : null}
              {notes.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.courseName} · {n.title}
                </option>
              ))}
            </select>

            <p className="mt-4 text-[12.5px] font-medium text-ink-600">题型</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {TYPES.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => toggleType(t.id)}
                  aria-pressed={types.includes(t.id)}
                  className={cn(
                    'rounded-full px-3 py-1.5 text-[12.5px] font-medium transition-colors',
                    types.includes(t.id)
                      ? 'bg-brand-700 text-white'
                      : 'bg-ink-100 text-ink-600 hover:bg-ink-200',
                  )}
                >
                  {t.name}
                </button>
              ))}
            </div>

            <div className="mt-4 grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[12.5px] font-medium text-ink-600" htmlFor="q-count">
                  数量
                </label>
                <select
                  id="q-count"
                  value={count}
                  onChange={(e) => setCount(Number(e.target.value))}
                  className="mt-1.5 h-10 w-full rounded-lg border border-line bg-ink-50/60 px-2.5 text-[13.5px] text-ink-800 outline-none focus:border-brand-500 focus:bg-white"
                >
                  {[4, 6, 8, 10].map((n) => (
                    <option key={n} value={n}>
                      {n} 题
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[12.5px] font-medium text-ink-600" htmlFor="q-diff">
                  难度
                </label>
                <select
                  id="q-diff"
                  value={difficulty}
                  onChange={(e) => setDifficulty(e.target.value as '' | '1' | '2' | '3')}
                  className="mt-1.5 h-10 w-full rounded-lg border border-line bg-ink-50/60 px-2.5 text-[13.5px] text-ink-800 outline-none focus:border-brand-500 focus:bg-white"
                >
                  {DIFFICULTY.map((d) => (
                    <option key={d.value || 'any'} value={d.value}>
                      {d.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <Button
              className="mt-4"
              block
              loading={loading}
              onClick={regenerate}
              icon={loading ? undefined : <Sparkles size={16} />}
            >
              {loading ? 'AI 正在出题…' : '重新生成题目'}
            </Button>

            <div className="mt-3 flex items-center gap-1.5 text-[11.5px] leading-5 text-ink-400">
              <RefreshCw size={12} className="shrink-0" />
              Mock 演示：题目为本地模拟，不会调用真实题库接口
            </div>
          </Card>

          <Card className="mt-4 p-4">
            <h2 className="text-[14px] font-semibold text-ink-900">按笔记出题</h2>
            <p className="mt-1 text-[12.5px] text-ink-500">从某份笔记直接进入题库，只看它的题目。</p>
            <ul className="mt-3 space-y-1.5">
              {notes.slice(0, 5).map((n) => (
                <li key={n.id}>
                  <button
                    type="button"
                    onClick={() => {
                      setNoteId(n.id)
                      setScope(n.id)
                      setFilterType('all')
                      toast.push(`已切换到「${n.title}」的题目`, 'info')
                    }}
                    className={cn(
                      'w-full truncate rounded-lg px-3 py-2 text-left text-[13px] transition-colors',
                      scope === n.id
                        ? 'bg-brand-50 font-medium text-brand-800'
                        : 'text-ink-700 hover:bg-ink-100',
                    )}
                  >
                    {n.title}
                  </button>
                </li>
              ))}
              {notes.length === 0 ? (
                <li className="text-[13px] text-ink-400">还没有笔记</li>
              ) : null}
            </ul>
          </Card>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

function FilterChip({
  children,
  active,
  onClick,
}: {
  children: string
  active: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        'shrink-0 rounded-full px-3 py-1.5 text-[12.5px] font-medium whitespace-nowrap transition-colors',
        active ? 'bg-ink-900 text-white' : 'bg-ink-100 text-ink-600 hover:bg-ink-200',
      )}
    >
      {children}
    </button>
  )
}
