import { useEffect, useState } from 'react'

/** 监听页面滚动，返回当前可视章节 id（阅读器目录高亮） */
export function useScrollSpy(ids: string[], offset = 130): string {
  const key = ids.join('|')
  const [active, setActive] = useState(ids[0] ?? '')

  useEffect(() => {
    const list = key ? key.split('|') : []
    if (!list.length) return
    let raf = 0
    const onScroll = () => {
      if (raf) return
      raf = requestAnimationFrame(() => {
        raf = 0
        let current = list[0]
        for (const id of list) {
          const el = document.getElementById(id)
          if (!el) continue
          if (el.getBoundingClientRect().top - offset <= 0) current = id
          else break
        }
        // 滚到底部时点亮最后一章
        if (window.innerHeight + window.scrollY >= document.body.scrollHeight - 80) {
          current = list[list.length - 1]
        }
        setActive(current)
      })
    }
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', onScroll)
    return () => {
      if (raf) cancelAnimationFrame(raf)
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', onScroll)
    }
  }, [key, offset])

  return active
}
