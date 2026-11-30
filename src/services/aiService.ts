import type { ApocNoteAIService } from '../types'
import { apiBase, httpAiService } from './httpAiService'
import { mockAiService } from './mockAiService'

/**
 * 全局唯一 AI 入口。
 *
 * 第一阶段：默认 mockAiService（纯本地模拟数据）。
 * 第二阶段：在 .env.local 写入
 *   VITE_API_BASE=https://your-api.example.com
 *   VITE_USE_MOCK=false
 *   VITE_API_TOKEN=xxx
 * 即自动切到 httpAiService，业务代码无需改动。
 */
export function resolveMockMode(): boolean {
  return import.meta.env.VITE_USE_MOCK !== 'false' || !apiBase()
}

export const usingMockApi = resolveMockMode()

export const aiService: ApocNoteAIService = usingMockApi ? mockAiService : httpAiService
