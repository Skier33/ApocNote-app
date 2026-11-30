/**
 * 统一的 API 错误对象与「是否值得重试」判断。
 *
 * 单独成文件是为了让轮询器（audioJobRunner）和 HTTP 实现（httpAiService）
 * 都能引用，同时不产生循环依赖。httpAiService 仍然原样导出 ApiError，
 * 既有调用方（页面 / 测试）无需改 import 路径。
 */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details?: unknown

  constructor(message: string, init: { status: number; code: string; details?: unknown; cause?: unknown }) {
    super(message, init.cause === undefined ? undefined : { cause: init.cause })
    this.name = 'ApiError'
    this.status = init.status
    this.code = init.code
    if (init.details !== undefined) this.details = init.details
  }
}

/**
 * 轮询期间可以静默重试的错误：
 * - status 0：断网 / 后端重启 / 代理抖动，请求没拿到响应；
 * - 502 / 503 / 504：网关或后端临时不可用。
 * 404 / 409 / 4xx 与业务错误（job_failed 等）不重试，直接中止。
 */
export function isTransientError(err: unknown): boolean {
  if (!(err instanceof ApiError)) return false
  if (err.status === 0) return true
  return err.status === 502 || err.status === 503 || err.status === 504
}

// vvvvoyager and Skier
