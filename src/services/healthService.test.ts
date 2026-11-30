import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  backendAiName,
  backendStatusText,
  fetchBackendHealth,
  resetHealthCache,
  type HealthResponse,
} from './healthService'

/**
 * 后端状态展示（第七阶段）。
 *
 * 这些用例锁住三条底线：
 * 1. AI 提供商来自 /health，而不是写死 DeepSeek；
 * 2. configured 只能显示「已配置」，不能写成「云端已连接」；
 * 3. Mock 模式绝不请求 /health，后端不可用时如实说「状态未知」。
 */

const BASE = 'http://backend.test/api/v1'

function health(overrides: {
  provider?: 'qwen' | 'deepseek'
  aiConfigured?: boolean
  ossConfigured?: boolean
  bailianConfigured?: boolean
} = {}): HealthResponse {
  return {
    status: 'ok',
    app: 'ApocNote Backend',
    version: '0.4.0',
    time: '2026-11-28T12:00:00+00:00',
    database: { ready: true, dialect: 'sqlite', notes: 3 },
    ai: {
      provider: overrides.provider ?? 'qwen',
      configured: overrides.aiConfigured ?? true,
      model: overrides.provider === 'deepseek' ? 'deepseek-flash' : 'qwen-plus',
      baseUrl: 'https://example.test/v1',
      keySource: 'environment',
      keyFingerprint: 'sha256:abcdef123456',
    },
    asr: {
      provider: 'paraformer',
      configured: true,
      bailianConfigured: overrides.bailianConfigured ?? true,
      ossConfigured: overrides.ossConfigured ?? true,
      region: 'cn-beijing',
      model: 'paraformer-v2',
      requestBaseUrl: 'https://workspace.cn-beijing.maas.aliyuncs.com',
      keySource: 'environment',
    },
  }
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

beforeEach(() => {
  resetHealthCache()
})

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  resetHealthCache()
})

describe('backendStatusText', () => {
  it('Qwen 已配置时显示 Qwen，而不是写死 DeepSeek', () => {
    const text = backendStatusText({ kind: 'ready', health: health({ provider: 'qwen' }) })
    expect(text).toBe('真实模式 · AI：Qwen（已配置） · OSS：已配置 · Paraformer：已配置')
    expect(text).not.toContain('DeepSeek')
  })

  it('DeepSeek 已配置时跟随 health 显示 DeepSeek', () => {
    const text = backendStatusText({ kind: 'ready', health: health({ provider: 'deepseek' }) })
    expect(text).toBe('真实模式 · AI：DeepSeek（已配置） · OSS：已配置 · Paraformer：已配置')
  })

  it('未配置时如实标注未配置，不冒充云端已连接', () => {
    const text = backendStatusText({
      kind: 'ready',
      health: health({ aiConfigured: false, ossConfigured: false, bailianConfigured: false }),
    })
    expect(text).toBe('真实模式 · AI：Qwen（未配置） · OSS：未配置 · Paraformer：未配置')
    expect(text).not.toContain('已连接')
  })

  it('后端不可用时只说状态未知，不猜测提供商', () => {
    const text = backendStatusText({ kind: 'error', message: 'Failed to fetch' })
    expect(text).toBe('真实模式 · 后端状态未知，请检查服务')
    expect(text).not.toContain('Qwen')
    expect(text).not.toContain('DeepSeek')
  })

  it('Mock 模式明确标注本地模拟数据', () => {
    expect(backendStatusText({ kind: 'mock' })).toBe('Mock 演示模式 · 本地模拟数据')
  })

  it('读取中不提前断言提供商', () => {
    expect(backendStatusText({ kind: 'loading' })).toBe('真实模式 · 正在读取后端配置…')
    expect(backendAiName({ kind: 'loading' })).toBe('AI')
  })
})

describe('fetchBackendHealth', () => {
  it('Mock 模式绝不请求 /health', async () => {
    vi.stubEnv('VITE_USE_MOCK', 'true')
    vi.stubEnv('VITE_API_BASE', BASE)
    const fetchSpy = vi.fn()
    vi.stubGlobal('fetch', fetchSpy)

    await expect(fetchBackendHealth()).rejects.toThrow('Mock 模式不请求后端健康检查')
    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it('真实模式读取 /health，并原样使用后端 provider', async () => {
    vi.stubEnv('VITE_USE_MOCK', 'false')
    vi.stubEnv('VITE_API_BASE', BASE)
    const fetchSpy = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
      jsonResponse(health({ provider: 'deepseek' })),
    )
    vi.stubGlobal('fetch', fetchSpy)

    const result = await fetchBackendHealth()
    expect(result.ai.provider).toBe('deepseek')
    expect(result.asr.ossConfigured).toBe(true)
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    expect(fetchSpy.mock.calls[0][0]).toBe(`${BASE}/health`)
  })

  it('后端不可达时给出「连不上后端」，页面显示状态未知', async () => {
    vi.stubEnv('VITE_USE_MOCK', 'false')
    vi.stubEnv('VITE_API_BASE', BASE)
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch')
      }),
    )

    await expect(fetchBackendHealth()).rejects.toThrow('连不上后端')
    expect(backendStatusText({ kind: 'error', message: '连不上后端' })).toBe(
      '真实模式 · 后端状态未知，请检查服务',
    )
  })

  it('HTTP 错误不会被当成已配置', async () => {
    vi.stubEnv('VITE_USE_MOCK', 'false')
    vi.stubEnv('VITE_API_BASE', BASE)
    vi.stubGlobal('fetch', vi.fn(async () => jsonResponse({ error: 'boom' }, 503)))

    await expect(fetchBackendHealth()).rejects.toThrow('HTTP 503')
  })

  it('响应结构不符合约定时明确报错，而不是渲染半截状态', async () => {
    vi.stubEnv('VITE_USE_MOCK', 'false')
    vi.stubEnv('VITE_API_BASE', BASE)
    vi.stubGlobal('fetch', vi.fn(async () => jsonResponse({ ai: { provider: 'openai' } })))

    await expect(fetchBackendHealth()).rejects.toThrow('健康检查响应格式不符合约定')
  })
})
