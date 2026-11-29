import { resolveMockMode } from './aiService'
import { apiBase, apiToken } from './httpAiService'

/**
 * 后端健康状态（第七阶段）。
 *
 * 页面只根据 `/api/v1/health` 的返回值展示「当前 AI 提供商 / 是否已配置」，
 * 不再把 Qwen 或 DeepSeek 写死在文案里。
 *
 * 注意：`configured: true` 只表示后端读到了密钥字段，
 * 不代表云端可达、额度充足或调用一定成功，因此 UI 只能写「已配置」，
 * 不能写「云端已连接」。
 */

export type AiProvider = 'qwen' | 'deepseek'

export interface AiHealth {
  provider: AiProvider
  configured: boolean
  model: string
  baseUrl: string
  keySource: string
  keyFingerprint: string | null
}

export interface AsrHealth {
  provider: string
  configured: boolean
  bailianConfigured: boolean
  ossConfigured: boolean
  region: string
  model: string
  requestBaseUrl: string
  keySource: string
}

export interface DatabaseHealth {
  ready: boolean
  dialect: string
  path?: string
  notes: number
}

export interface HealthResponse {
  status: string
  app: string
  version: string
  time: string
  database: DatabaseHealth
  ai: AiHealth
  asr: AsrHealth
}

export class HealthRequestError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'HealthRequestError'
    this.status = status
  }
}

const HEALTH_TTL_MS = 15_000

let cached: { at: number; value: HealthResponse } | null = null
let inFlight: Promise<HealthResponse> | null = null

/** 测试或手动刷新时清空缓存；页面正常使用不需要调用。 */
export function resetHealthCache(): void {
  cached = null
  inFlight = null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isHealthResponse(value: unknown): value is HealthResponse {
  if (!isRecord(value) || !isRecord(value.ai) || !isRecord(value.asr) || !isRecord(value.database)) {
    return false
  }
  const ai = value.ai
  const asr = value.asr
  return (
    (ai.provider === 'qwen' || ai.provider === 'deepseek') &&
    typeof ai.configured === 'boolean' &&
    typeof ai.model === 'string' &&
    typeof asr.ossConfigured === 'boolean' &&
    typeof asr.bailianConfigured === 'boolean' &&
    typeof value.database.ready === 'boolean'
  )
}

/** 真正发起请求（不做 Mock 判断），缓存 15 秒并合并并发请求。 */
export async function requestBackendHealth(): Promise<HealthResponse> {
  if (inFlight) return inFlight

  const promise = (async () => {
    const base = apiBase()
    if (!base) throw new HealthRequestError('未配置 VITE_API_BASE', 0)

    const headers = new Headers({ Accept: 'application/json' })
    if (apiToken()) headers.set('Authorization', `Bearer ${apiToken()}`)

    let response: Response
    try {
      response = await fetch(`${base}/health`, { headers })
    } catch (err) {
      const reason = err instanceof Error ? err.message : String(err)
      throw new HealthRequestError(`连不上后端（${reason || '网络错误'}）`, 0)
    }
    if (!response.ok) throw new HealthRequestError(`后端返回 HTTP ${response.status}`, response.status)

    let body: unknown
    try {
      body = await response.json()
    } catch {
      throw new HealthRequestError('健康检查响应不是合法 JSON', response.status)
    }
    if (!isHealthResponse(body)) {
      throw new HealthRequestError('健康检查响应格式不符合约定', response.status)
    }
    return body
  })()

  inFlight = promise
  try {
    const value = await promise
    cached = { at: Date.now(), value }
    return value
  } finally {
    if (inFlight === promise) inFlight = null
  }
}

/** 页面入口：Mock 模式绝不请求后端。 */
export function fetchBackendHealth(): Promise<HealthResponse> {
  if (resolveMockMode()) {
    return Promise.reject(new HealthRequestError('Mock 模式不请求后端健康检查', 0))
  }
  if (cached && Date.now() - cached.at < HEALTH_TTL_MS) {
    return Promise.resolve(cached.value)
  }
  return requestBackendHealth()
}

export type BackendHealthState =
  | { kind: 'mock' }
  | { kind: 'loading' }
  | { kind: 'ready'; health: HealthResponse }
  | { kind: 'error'; message: string }

export function aiProviderLabel(provider: AiProvider | string | null | undefined): string {
  if (provider === 'deepseek') return 'DeepSeek'
  if (provider === 'qwen') return 'Qwen'
  return 'AI'
}

function configuredLabel(configured: boolean): string {
  return configured ? '已配置' : '未配置'
}

/**
 * 侧边栏 / 首页共用的状态文案。
 *
 * - `configured` 只写「已配置」，不写「已连接」；
 * - 后端请求失败时不猜配置，直接说明状态未知；
 * - Mock 模式不读健康接口，明确标注本地模拟数据。
 */
export function backendStatusText(state: BackendHealthState): string {
  if (state.kind === 'mock') return 'Mock 演示模式 · 本地模拟数据'
  if (state.kind === 'loading') return '真实模式 · 正在读取后端配置…'
  if (state.kind === 'error') return '真实模式 · 后端状态未知，请检查服务'

  const { ai, asr } = state.health
  return (
    `真实模式 · AI：${aiProviderLabel(ai.provider)}（${configuredLabel(ai.configured)}）` +
    ` · OSS：${configuredLabel(asr.ossConfigured)}` +
    ` · Paraformer：${configuredLabel(asr.bailianConfigured)}`
  )
}

/** 首页 hero / QuickLink 用的提供商名称；读不到状态时用中性词「AI」。 */
export function backendAiName(state: BackendHealthState): string {
  return state.kind === 'ready' ? aiProviderLabel(state.health.ai.provider) : 'AI'
}
