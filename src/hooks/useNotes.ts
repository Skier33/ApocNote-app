import { useCallback, useMemo, useState } from 'react'
import { storage } from '../services/storageService'
import type { ClassNote } from '../types'

export interface NotesQuery {
  keyword?: string
  courseId?: string | 'all'
}

/** 笔记列表的数据入口：读取、搜索、分类、删除都走 LocalStorage */
export function useNotes(query: NotesQuery = {}) {
  const [notes, setNotes] = useState<ClassNote[]>(() => storage.getNotes())

  const refresh = useCallback(() => {
    setNotes(storage.getNotes())
  }, [])

  const remove = useCallback((id: string) => {
    setNotes(storage.deleteNote(id))
  }, [])

  const filtered = useMemo(() => {
    const kw = (query.keyword ?? '').trim().toLowerCase()
    const courseId = query.courseId ?? 'all'
    return notes.filter((n) => {
      if (courseId !== 'all' && n.courseId !== courseId) return false
      if (!kw) return true
      const haystack = [
        n.title,
        n.courseName,
        n.summary,
        n.chapterLabel,
        n.keywords.join(' '),
        n.chapters.map((c) => c.title).join(' '),
      ]
        .join(' ')
        .toLowerCase()
      return haystack.includes(kw)
    })
  }, [notes, query.keyword, query.courseId])

  const grouped = useMemo(() => {
    const map = new Map<string, ClassNote[]>()
    for (const n of filtered) {
      const list = map.get(n.courseName) ?? []
      list.push(n)
      map.set(n.courseName, list)
    }
    return Array.from(map, ([courseName, items]) => ({ courseName, items }))
  }, [filtered])

  return { notes, filtered, grouped, remove, refresh }
}
