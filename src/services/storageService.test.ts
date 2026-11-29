import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mockCourses } from '../data/mockCourses'
import { demoNote } from '../data/mockNote'
import { demoQuestions } from '../data/mockQuestions'
import type { ClassNote, Course, PendingJob, Question } from '../types'
import { STORAGE_KEYS, storage } from './storageService'

/**
 * 存储清理与偏好保留（第七阶段）。
 *
 * 隔离规则：真实后端 id 为 `note_*` / `q_*`，Mock 为 `note-*` / `q-*`；
 * 课程按 `mockCourses` 的 id 识别。真实模式清理演示数据时，
 * 必须保留真实笔记 / 题目 / 已提交任务 / 用户自建课程 / 用户偏好。
 */

class MemoryStorage {
  private data = new Map<string, string>()

  get length(): number {
    return this.data.size
  }

  clear(): void {
    this.data.clear()
  }

  getItem(key: string): string | null {
    return this.data.has(key) ? this.data.get(key)! : null
  }

  key(index: number): string | null {
    return Array.from(this.data.keys())[index] ?? null
  }

  removeItem(key: string): void {
    this.data.delete(key)
  }

  setItem(key: string, value: string): void {
    this.data.set(key, value)
  }
}

function setRaw<T>(key: string, value: T): void {
  localStorage.setItem(key, JSON.stringify(value))
}

function getRaw<T>(key: string): T {
  const raw = localStorage.getItem(key)
  expect(raw).not.toBeNull()
  return JSON.parse(raw!) as T
}

const realNote: ClassNote = {
  ...demoNote,
  id: 'note_real_001',
  courseId: 'course-custom',
  courseName: '自建课程',
}

const linkedDemoCourseNote: ClassNote = {
  ...demoNote,
  id: 'note_real_002',
  courseId: 'course-math',
  courseName: '高等数学（上）',
}

const realQuestion: Question = {
  ...demoQuestions[0],
  id: 'q_real_001',
  noteId: 'note_real_001',
}

const customCourse: Course = {
  id: 'course-custom',
  name: '自建课程',
  teacher: '我',
  code: 'SELF01',
  accent: 'cyan',
  lessonCount: 1,
  category: '自建课程',
}

beforeEach(() => {
  vi.stubGlobal('localStorage', new MemoryStorage() as unknown as Storage)
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('purgeDemoData：真实模式清理', () => {
  it('删除 Mock 笔记，保留真实 note_* 笔记', () => {
    setRaw(STORAGE_KEYS.notes, [demoNote, realNote])
    storage.purgeDemoData()
    expect(getRaw<ClassNote[]>(STORAGE_KEYS.notes).map((n) => n.id)).toEqual([realNote.id])
  })

  it('删除 Mock 题目，保留真实 q_* 题目', () => {
    setRaw(STORAGE_KEYS.questions, [demoQuestions[0], realQuestion])
    storage.purgeDemoData()
    expect(getRaw<Question[]>(STORAGE_KEYS.questions).map((q) => q.id)).toEqual([realQuestion.id])
  })

  it('删除未被真实笔记引用的演示课程，保留自建课程和真实笔记关联的演示课程', () => {
    setRaw(STORAGE_KEYS.courses, [...mockCourses, customCourse])
    setRaw(STORAGE_KEYS.notes, [realNote, linkedDemoCourseNote])
    storage.purgeDemoData()

    const ids = getRaw<Course[]>(STORAGE_KEYS.courses).map((c) => c.id)
    expect(ids).toContain('course-math') // 被真实 note_real_002 引用，保留
    expect(ids).toContain('course-custom') // 用户自建，保留
    expect(ids).not.toContain('course-ds') // 未被真实笔记引用，删除
    expect(ids).not.toContain('course-history')
  })

  it('保留已提交的真实任务，清理未提交的 Mock 任务', () => {
    const realJob: PendingJob = {
      id: 'job-local-1',
      courseName: '高等数学',
      style: 'standard',
      mode: 'detailed',
      file: null,
      createdAt: 1,
      source: 'real',
      jobId: 'job_real_001',
    }
    setRaw(STORAGE_KEYS.job, realJob)
    storage.purgeDemoData()
    expect(storage.getJob()).toEqual(realJob)

    const mockJob: PendingJob = { ...realJob, id: 'job-local-2', source: 'mock', jobId: undefined }
    setRaw(STORAGE_KEYS.job, mockJob)
    storage.purgeDemoData()
    expect(storage.getJob()).toBeNull()
  })

  it('清理演示数据时不清空用户偏好', () => {
    storage.saveSettings({ style: 'elegant', mode: 'concise' })
    setRaw(STORAGE_KEYS.notes, [demoNote])
    storage.purgeDemoData()
    expect(storage.getSettings()).toEqual({ style: 'elegant', mode: 'concise' })
  })
})

describe('seed：首次播种与再次进入', () => {
  it('首次进入写入默认偏好', () => {
    storage.seed()
    expect(storage.getSettings()).toEqual({ style: 'standard', mode: 'detailed' })
  })

  it('真实 → Mock 切换后再次 seed 不重置已有偏好', () => {
    storage.seed()
    storage.saveSettings({ style: 'elegant', mode: 'concise' })
    storage.purgeDemoData() // 真实模式清理，保留 settings
    storage.seed() // 切回 Mock

    expect(storage.getSettings()).toEqual({ style: 'elegant', mode: 'concise' })
  })

  it('再次 seed 恢复演示数据，但保留真实笔记与自建课程', () => {
    setRaw(STORAGE_KEYS.notes, [realNote])
    setRaw(STORAGE_KEYS.courses, [customCourse])
    storage.seed()

    const noteIds = getRaw<ClassNote[]>(STORAGE_KEYS.notes).map((n) => n.id)
    expect(noteIds).toContain(realNote.id)
    expect(noteIds).toContain(demoNote.id)

    const courseIds = getRaw<Course[]>(STORAGE_KEYS.courses).map((c) => c.id)
    expect(courseIds).toContain(customCourse.id)
    expect(courseIds).toContain('course-math')

    expect(storage.isSeeded()).toBe(true)
  })
})
