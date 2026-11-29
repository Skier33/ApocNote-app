import { renderToStaticMarkup } from 'react-dom/server'
import type { ErrorInfo, ReactElement } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  ERROR_FALLBACK_HINT,
  ERROR_FALLBACK_TITLE,
  ErrorBoundary,
  ErrorFallback,
} from './ErrorBoundary'

/**
 * 顶层错误兜底（第七阶段）。
 *
 * 要求：子树异常时显示可操作的兜底页，而不是白屏；兜底页不泄露业务数据 / 密钥。
 * 这里用 getDerivedStateFromError + render() 验证边界状态切换与兜底 HTML，
 * 并用 componentDidCatch 验证错误会被记录而不是静默吞掉。
 */

afterEach(() => {
  vi.restoreAllMocks()
})

describe('ErrorBoundary', () => {
  it('getDerivedStateFromError 会把边界切到错误状态', () => {
    expect(ErrorBoundary.getDerivedStateFromError()).toEqual({ hasError: true })
  })

  it('未出错时原样渲染子树', () => {
    const boundary = new ErrorBoundary({ children: <span>正常内容</span> })
    const html = renderToStaticMarkup(boundary.render() as ReactElement)
    expect(html).toContain('正常内容')
    expect(html).not.toContain(ERROR_FALLBACK_TITLE)
  })

  it('出错后渲染兜底页，而不是白屏', () => {
    const boundary = new ErrorBoundary({ children: <span>正常内容</span> })
    boundary.state = { hasError: true }
    const html = renderToStaticMarkup(boundary.render() as ReactElement)

    expect(html).toContain(ERROR_FALLBACK_TITLE)
    expect(html).toContain(ERROR_FALLBACK_HINT)
    expect(html).toContain('刷新页面')
    expect(html).toContain('返回首页')
    expect(html).not.toContain('正常内容')
  })

  it('兜底页不包含敏感信息或内部数据', () => {
    const html = renderToStaticMarkup(<ErrorFallback />)
    for (const forbidden of ['sk-', 'DASHSCOPE', 'DEEPSEEK', 'localStorage', 'AccessKey', 'jobId']) {
      expect(html).not.toContain(forbidden)
    }
  })

  it('componentDidCatch 记录错误而不是静默吞掉', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    const boundary = new ErrorBoundary({ children: null })
    boundary.componentDidCatch(new Error('boom'), { componentStack: '\n at BrokenPage' } as ErrorInfo)

    expect(spy).toHaveBeenCalledTimes(1)
    const logged = spy.mock.calls.flat().map(String).join(' ')
    expect(logged).toContain('boom')
    expect(logged).toContain('BrokenPage')
    expect(logged).not.toContain('sk-')
  })
})
