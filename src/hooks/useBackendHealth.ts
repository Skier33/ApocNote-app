import { useEffect, useState } from 'react'
import { usingMockApi } from '../services/aiService'
import { fetchBackendHealth, type BackendHealthState } from '../services/healthService'

/**
 * 读取后端健康状态（Sidebar / 首页共用）。
 *
 * Mock 模式直接返回 `mock`，绝不发起网络请求；
 * 真实模式读取失败时只标记「状态未知」，不编造提供商或配置结果。
 */
export function useBackendHealth(): BackendHealthState {
  const [state, setState] = useState<BackendHealthState>(() =>
    usingMockApi ? { kind: 'mock' } : { kind: 'loading' },
  )

  useEffect(() => {
    if (usingMockApi) return
    let active = true
    fetchBackendHealth()
      .then((health) => {
        if (active) setState({ kind: 'ready', health })
      })
      .catch((err: unknown) => {
        if (!active) return
        const message = err instanceof Error ? err.message : '后端状态未知'
        setState({ kind: 'error', message })
      })
    return () => {
      active = false
    }
  }, [])

  return state
}
