import { afterEach, describe, expect, it, vi } from 'vitest'

/**
 * Mock / 真实后端的切换（第八节「原有 Mock 模式测试」）。
 *
 * 第三阶段只改了后端，前端接口没变；这里锁住三件事：
 * 1. 默认环境仍然走 mockAiService，开发时不需要后端也能完整跑通；
 * 2. VITE_USE_MOCK=false 且配置了 VITE_API_BASE 才切到 httpAiService；
 * 3. 只关 Mock 但没配 API 地址时回落 Mock，绝不向空地址发请求。
 *
 * 前端永远不配置 DeepSeek / DashScope 密钥，密钥只存在于 backend/.env。
 */

async function loadService() {
  vi.resetModules()
  return import('./aiService')
}

afterEach(() => {
  vi.unstubAllEnvs()
  vi.resetModules()
})

describe('AI 服务选择：Mock 优先，真实模式需显式开启', () => {
  it('默认环境使用 Mock（无需后端）', async () => {
    vi.stubEnv('VITE_USE_MOCK', '')
    vi.stubEnv('VITE_API_BASE', '')
    const { aiService, usingMockApi } = await loadService()
    const { mockAiService } = await import('./mockAiService')
    expect(usingMockApi).toBe(true)
    expect(aiService).toBe(mockAiService)
  })

  it('VITE_USE_MOCK=false + VITE_API_BASE 时切到真实后端', async () => {
    vi.stubEnv('VITE_USE_MOCK', 'false')
    vi.stubEnv('VITE_API_BASE', 'http://localhost:8000/api/v1/')
    const { aiService, usingMockApi } = await loadService()
    const { httpAiService } = await import('./httpAiService')
    expect(usingMockApi).toBe(false)
    expect(aiService).toBe(httpAiService)
  })

  it('VITE_USE_MOCK=false 但没配 VITE_API_BASE：回落 Mock，不向空地址发请求', async () => {
    vi.stubEnv('VITE_USE_MOCK', 'false')
    vi.stubEnv('VITE_API_BASE', '')
    const { aiService, usingMockApi } = await loadService()
    const { mockAiService } = await import('./mockAiService')
    expect(usingMockApi).toBe(true)
    expect(aiService).toBe(mockAiService)
  })

  it('VITE_USE_MOCK=true 即使配置了后端地址也保持 Mock', async () => {
    vi.stubEnv('VITE_USE_MOCK', 'true')
    vi.stubEnv('VITE_API_BASE', 'http://localhost:8000/api/v1')
    const { aiService, usingMockApi } = await loadService()
    const { mockAiService } = await import('./mockAiService')
    expect(usingMockApi).toBe(true)
    expect(aiService).toBe(mockAiService)
  })
})