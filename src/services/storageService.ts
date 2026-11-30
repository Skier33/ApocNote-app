import { demoNote } from '../data/mockNote'
import { demoQuestions } from '../data/mockQuestions'
import { seedNotes } from '../data/seedNotes'
import { noteTranscripts } from '../data/transcripts'
import { extractQuestionsFromTranscript } from './classQuestionService'
import type { ClassNote, Course, NoteMode, NoteStyle, PendingJob, Question } from '../types'
import { mockCourses } from '../data/mockCourses'
import { usingMockApi } from './aiService'

/**
 * LocalStorage 持久层。
 * 换成真实后端时，只有这个文件的实现需要被 API 请求替换，
 * hooks 与页面不感知存储方式。
 */

const NS = 'apocnote.v1'

export const STORAGE_KEYS = {
  notes: `${NS}.notes`,
  courses: `${NS}.courses`,
  questions: `${NS}.questions`,
  job: `${NS}.job`,
  settings: `${NS}.settings`,
  seeded: `${NS}.seeded`,
} as const

export interface AppSettings {
  style: NoteStyle
  mode: NoteMode
}

const DEFAULT_SETTINGS: AppSettings = { style: 'standard', mode: 'detailed' }

function read<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return fallback
    return JSON.parse(raw) as T
  } catch {
    return fallback
  }
}

function write<T>(key: string, value: T): void {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch (err) {
    // 隐私模式 / 超配额时不阻塞 UI
    console.warn('[ApocNote] 本地存储写入失败', err)
  }
}

function remove(key: string): void {
  try {
    localStorage.removeItem(key)
  } catch {
    /* noop */
  }
}

const byNewest = (a: ClassNote, b: ClassNote) => b.updatedAt - a.updatedAt

export const storage = {
  /* ---------------- 笔记 ---------------- */
  getNotes(): ClassNote[] {
    const list = read<ClassNote[]>(STORAGE_KEYS.notes, [])
    // Route 层再做一次隔离：Mock 只展示本地模拟笔记，真实笔记保留但不混入演示
    const visible = usingMockApi ? list.filter((n) => n.id.startsWith('note-')) : list
    return visible.sort(byNewest)
  },
  getNote(id: string): ClassNote | undefined {
    return storage.getNotes().find((n) => n.id === id)
  },
  saveNotes(notes: ClassNote[]): void {
    write(STORAGE_KEYS.notes, [...notes].sort(byNewest))
  },
  /** 新增或覆盖（按 id） */
  upsertNote(note: ClassNote): ClassNote[] {
    const list = read<ClassNote[]>(STORAGE_KEYS.notes, [])
    const i = list.findIndex((n) => n.id === note.id)
    if (i >= 0) list[i] = note
    else list.unshift(note)
    storage.saveNotes(list)
    return storage.getNotes()
  },
  deleteNote(id: string): ClassNote[] {
    const list = read<ClassNote[]>(STORAGE_KEYS.notes, []).filter((n) => n.id !== id)
    storage.saveNotes(list)
    return list
  },

  /* ---------------- 课程 ---------------- */
  getCourses(): Course[] {
    return read<Course[]>(STORAGE_KEYS.courses, [])
  },
  saveCourses(courses: Course[]): void {
    write(STORAGE_KEYS.courses, courses)
  },

  /* ---------------- 题库 ---------------- */
  getQuestions(): Question[] {
    const list = read<Question[]>(STORAGE_KEYS.questions, [])
    return usingMockApi ? list.filter((q) => q.id.startsWith('q-')) : list
  },
  saveQuestions(questions: Question[]): void {
    write(STORAGE_KEYS.questions, questions)
  },
  appendQuestions(questions: Question[]): Question[] {
    const list = [...questions, ...storage.getQuestions()]
    storage.saveQuestions(list)
    return list
  },

  /* ---------------- 生成任务上下文 ---------------- */
  getJob(): PendingJob | null {
    return read<PendingJob | null>(STORAGE_KEYS.job, null)
  },
  saveJob(job: PendingJob): void {
    write(STORAGE_KEYS.job, job)
  },
  clearJob(): void {
    remove(STORAGE_KEYS.job)
  },

  /* ---------------- 偏好 ---------------- */
  getSettings(): AppSettings {
    return { ...DEFAULT_SETTINGS, ...read<Partial<AppSettings>>(STORAGE_KEYS.settings, {}) }
  },
  saveSettings(patch: Partial<AppSettings>): AppSettings {
    const next = { ...storage.getSettings(), ...patch }
    write(STORAGE_KEYS.settings, next)
    return next
  },

  /* ---------------- 初始化 / 重置 ---------------- */
  isSeeded(): boolean {
    return read<boolean>(STORAGE_KEYS.seeded, false)
  },
  /**
   * 首次进入写入演示数据。
   * 课堂题目不是写死在数据里的：每份演示笔记都配一段模拟转录，
   * 播种时交给 classQuestionService 现场识别，识别不到就是空数组。
   */
  seed(force = false): void {
    if (storage.isSeeded() && !force) return
    const notes = [demoNote, ...seedNotes].map((note) => {
      const transcript = noteTranscripts[note.id]
      if (!transcript) return { ...note, classQuestions: [] }
      return {
        ...note,
        transcript: transcript.segments,
        classQuestions: extractQuestionsFromTranscript(transcript),
      }
    })
    // 按 id 合并而不是整体覆盖：从真实模式切回 Mock 时，真实笔记不能被示例数据冲掉
    const demoNoteIds = new Set(notes.map((n) => n.id))
    const keptNotes = read<ClassNote[]>(STORAGE_KEYS.notes, []).filter(
      (n) => !demoNoteIds.has(n.id),
    )
    write(STORAGE_KEYS.notes, [...notes, ...keptNotes])

    const demoQuestionIds = new Set(demoQuestions.map((q) => q.id))
    const keptQuestions = read<Question[]>(STORAGE_KEYS.questions, []).filter(
      (q) => !demoQuestionIds.has(q.id),
    )
    write(STORAGE_KEYS.questions, [...demoQuestions, ...keptQuestions])

    // 课程同样按 id 合并：恢复演示课程，但保留用户自建 / 真实笔记关联的课程
    const demoCourseIds = new Set(mockCourses.map((c) => c.id))
    const keptCourses = read<Course[]>(STORAGE_KEYS.courses, []).filter(
      (c) => !demoCourseIds.has(c.id),
    )
    write(STORAGE_KEYS.courses, [...mockCourses, ...keptCourses])

    // 默认偏好只在首次进入时写入；已有设置（例如切回 Mock 前保存的风格 / 详略）绝不重置
    const existingSettings = read<Partial<AppSettings> | null>(STORAGE_KEYS.settings, null)
    if (existingSettings === null) write(STORAGE_KEYS.settings, DEFAULT_SETTINGS)

    write(STORAGE_KEYS.seeded, true)
  },
  /**
   * 真实模式启动时清除本机残留的演示 / Mock 数据。
   * 真实后端的 id 采用 `note_*` / `q_*` 前缀（后端 new_id），
   * Mock 与内置示例使用 `note-*` / `q-*` 前缀，据此严格隔离；
   * 课程按 `mockCourses` 的 id 识别，真实笔记引用到的演示课程会保留；
   * 用户偏好（settings）不随模式切换清空，Mock 任务只清理未提交的，
   * 已提交的真实任务保留以便刷新恢复。
   */
  purgeDemoData(): void {
    const notes = read<ClassNote[]>(STORAGE_KEYS.notes, []).filter((n) =>
      n.id.startsWith('note_'),
    )
    write(STORAGE_KEYS.notes, notes)

    const questions = read<Question[]>(STORAGE_KEYS.questions, []).filter((q) =>
      q.id.startsWith('q_'),
    )
    write(STORAGE_KEYS.questions, questions)

    const realCourseIds = new Set(notes.map((n) => n.courseId))
    const demoCourseIds = new Set(mockCourses.map((c) => c.id))
    const courses = read<Course[]>(STORAGE_KEYS.courses, []).filter(
      (c) => !demoCourseIds.has(c.id) || realCourseIds.has(c.id),
    )
    write(STORAGE_KEYS.courses, courses)

    const job = read<PendingJob | null>(STORAGE_KEYS.job, null)
    // 真实任务即使来自旧版本（没有 source 字段），只要已有 jobId 就必须保留以支持刷新恢复
    if (job && job.source !== 'real' && !job.jobId) remove(STORAGE_KEYS.job)
    remove(STORAGE_KEYS.seeded)
  },
  reset(): void {
    Object.values(STORAGE_KEYS).forEach(remove)
  },
}
