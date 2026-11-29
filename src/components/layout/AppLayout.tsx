import { useEffect, useState } from 'react'
import { Menu, X } from 'lucide-react'
import { Outlet, useLocation } from 'react-router-dom'
import { Logo } from './Logo'
import { Sidebar } from './Sidebar'

/** 应用外壳：桌面端固定深蓝侧栏，移动端顶部条 + 抽屉 */
export function AppLayout() {
  const [drawer, setDrawer] = useState(false)
  const { pathname } = useLocation()

  useEffect(() => {
    window.scrollTo({ top: 0, left: 0 })
  }, [pathname])

  useEffect(() => {
    document.body.style.overflow = drawer ? 'hidden' : ''
    return () => {
      document.body.style.overflow = ''
    }
  }, [drawer])

  return (
    <div className="min-h-screen bg-canvas">
      <aside className="kn-no-print fixed inset-y-0 left-0 z-40 hidden w-64 lg:block">
        <Sidebar />
      </aside>

      <header className="kn-no-print sticky top-0 z-30 flex h-14 items-center justify-between border-b border-line bg-white/92 px-4 backdrop-blur lg:hidden">
        <Logo />
        <button
          type="button"
          onClick={() => setDrawer(true)}
          aria-label="打开导航菜单"
          className="grid size-9 place-items-center rounded-lg text-ink-600 hover:bg-ink-100"
        >
          <Menu size={20} />
        </button>
      </header>

      {drawer && (
        <div className="kn-no-print fixed inset-0 z-50 lg:hidden">
          <button
            type="button"
            aria-label="关闭导航菜单"
            className="absolute inset-0 bg-ink-900/45 backdrop-blur-[1px]"
            onClick={() => setDrawer(false)}
          />
          <div className="absolute inset-y-0 left-0 flex w-[276px] max-w-[86vw] flex-col shadow-lift">
            <button
              type="button"
              onClick={() => setDrawer(false)}
              aria-label="关闭导航菜单"
              className="absolute top-4 right-4 z-10 grid size-8 place-items-center rounded-lg text-white/60 hover:bg-white/10 hover:text-white"
            >
              <X size={18} />
            </button>
            <Sidebar onNavigate={() => setDrawer(false)} />
          </div>
        </div>
      )}

      <main className="lg:pl-64">
        <Outlet />
      </main>
    </div>
  )
}
