import { Component, type ErrorInfo, type ReactNode } from 'react'

/**
 * 顶层错误边界（第七阶段）。
 *
 * 目标是避免任何一个页面渲染异常把整站变成白屏：
 * - 捕获子树渲染 / 生命周期错误，显示统一兜底页；
 * - 兜底页只提供「刷新页面」「返回首页」，不展示错误细节、业务数据或密钥；
 * - 仍通过 console.error 记录一次错误，方便本地排查，不静默吞掉。
 */

export const ERROR_FALLBACK_TITLE = '页面出现了一点问题'
export const ERROR_FALLBACK_HINT = '请刷新页面，或返回首页重新进入。'

interface ErrorBoundaryProps {
  children: ReactNode
}

interface ErrorBoundaryState {
  hasError: boolean
}

const primaryButton =
  'inline-flex h-10 items-center justify-center rounded-lg bg-brand-700 px-4 text-sm font-medium text-white transition-colors hover:bg-brand-800'
const outlineLink =
  'inline-flex h-10 items-center justify-center rounded-lg border border-line bg-white px-4 text-sm font-medium text-ink-700 transition-colors hover:border-brand-300 hover:text-brand-700'

export function ErrorFallback() {
  return (
    <main
      role="alert"
      className="grid min-h-screen place-items-center bg-canvas px-4 py-10 text-ink-800"
    >
      <div className="w-full max-w-md rounded-2xl border border-ink-200 bg-white p-8 text-center shadow-card">
        <p className="text-[11px] font-semibold tracking-[0.2em] text-brand-600 uppercase">ApocNote</p>
        <h1 className="mt-3 text-[22px] font-semibold tracking-tight text-ink-900">
          {ERROR_FALLBACK_TITLE}
        </h1>
        <p className="mt-2 text-[13.5px] leading-6 text-ink-500">{ERROR_FALLBACK_HINT}</p>
        <div className="mt-6 flex flex-col gap-2 sm:flex-row sm:justify-center">
          <button type="button" className={primaryButton} onClick={() => window.location.reload()}>
            刷新页面
          </button>
          <a className={outlineLink} href="/">
            返回首页
          </a>
        </div>
      </div>
    </main>
  )
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false }

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // 只记录错误对象与组件栈，不输出 localStorage、笔记内容或密钥
    console.error('[ApocNote] 页面渲染异常', error, info.componentStack)
  }

  render(): ReactNode {
    if (this.state.hasError) return <ErrorFallback />
    return this.props.children
  }
}
