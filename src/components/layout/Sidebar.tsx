import { NavLink } from 'react-router-dom'
import { GraduationCap, LayoutDashboard, ListChecks, NotebookPen, UploadCloud } from 'lucide-react'
import { useBackendHealth } from '../../hooks/useBackendHealth'
import { usingMockApi } from '../../services/aiService'
import { backendStatusText } from '../../services/healthService'
import { cn } from '../../utils/cn'
import { Logo } from './Logo'

const NAV = [
  { to: '/', label: '学习概览', icon: LayoutDashboard, end: true },
  { to: '/notes', label: '我的笔记', icon: NotebookPen, end: false },
  { to: '/courses', label: '我的课程', icon: GraduationCap, end: false },
  { to: '/questions', label: '智能题库', icon: ListChecks, end: false },
]

export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const health = useBackendHealth()

  return (
    <div className="flex h-full flex-col bg-brand-950 text-white/70">
      <div className="px-5 pt-5 pb-6">
        <NavLink to="/" onClick={onNavigate} aria-label="ApocNote 首页">
          <Logo onDark />
        </NavLink>
      </div>

      <nav className="flex-1 space-y-1 px-3">
        <p className="px-3 pb-2 text-[11px] font-medium tracking-[0.18em] text-white/35 uppercase">
          工作台
        </p>
        {NAV.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(
                'flex items-center gap-3 rounded-lg px-3 py-2.5 text-[14px] font-medium transition-colors',
                isActive
                  ? 'bg-white/10 text-white shadow-inner'
                  : 'hover:bg-white/[0.06] hover:text-white',
              )
            }
          >
            <Icon size={17} strokeWidth={2} />
            {label}
          </NavLink>
        ))}

        <div className="pt-5">
          <NavLink
            to="/upload"
            onClick={onNavigate}
            className="flex items-center justify-center gap-2 rounded-lg bg-white px-3 py-2.5 text-[14px] font-semibold text-brand-900 transition-transform hover:bg-brand-50 active:scale-[0.98]"
          >
            <UploadCloud size={17} strokeWidth={2.2} />
            上传课堂
          </NavLink>
          <p className="mt-2.5 px-1 text-[11.5px] leading-relaxed text-white/35">
            {usingMockApi
              ? 'Mock 演示：MP3 / WAV / M4A / MP4，单文件 ≤ 512MB'
              : '真实模式：MP3 / WAV / M4A / AAC / OGG / FLAC，≤ 2GB / 12 小时'}
          </p>
        </div>
      </nav>

      <div className="mt-6 border-t border-white/10 p-4">
        <div className="flex items-center gap-3">
          <span className="grid size-9 shrink-0 place-items-center rounded-full bg-brand-700 text-[13px] font-semibold text-white">
            A
          </span>
          <div className="min-w-0 leading-tight">
            <p className="truncate text-[13.5px] font-medium text-white">我的空间</p>
            <p className="truncate text-[11.5px] text-white/40">课堂知识管理</p>
          </div>
        </div>
        <p className="mt-3 rounded-md bg-white/[0.06] px-2.5 py-1.5 text-[11px] leading-relaxed text-white/45">
          {backendStatusText(health)}
        </p>
      </div>
    </div>
  )
}
