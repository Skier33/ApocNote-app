import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, httpAiService } from './httpAiService'

/**
 * 前端 HTTP 错误处理（补充修复任务 4）。
 *
 * 断言的都是后端真实会发出的信封（backend/app/services/errors.py）：
 *   {"error": {"code": "...", "message": "...", "path": "...", "details": [...]}}
 * 目标：用户至少能看到「为什么失败」，而不是只有一句 HTTP 503 / 502。
 */

const BASE = 'http://backend.test/api/v1'
const TOKEN = 'sk-FRONTEND-TEST-TOKEN-MUST-NOT-LEAK'

function respondWith(init: {
  status: number
  statusText?: string
  body: string
  contentType?: string
}): Response {
  return new Response(init.body, {
    status: init.status,
    statusText: init.statusText,
    headers: { 'Content-Type': init.contentType ?? 'application/json' },
  })
}

function envelope(code: string, message: string, details?: unknown): string {
  return JSON.stringify({ error: { code, message, path: '/api/v1/notes/generate', ...(details ? { details } : {}) } })
}

const REQUEST_BODY = { courseName: '高等数学', style: 'standard', mode: 'detailed' } as never

async function expectFailure(fetchImpl: () => Promise<Response>): Promise<ApiError> {
  vi.stubGlobal('fetch', vi.fn(fetchImpl))
  const err = await httpAiService.generateNote(REQUEST_BODY).catch((e: unknown) => e)
  expect(err).toBeInstanceOf(ApiError)
  return err as ApiError
}

beforeEach(() => {
  vi.stubEnv('VITE_API_BASE', BASE)
  vi.stubEnv('VITE_API_TOKEN', TOKEN)
})

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('后端错误信封 → 可读的结构化错误', () => {
  it('503 qwen_not_configured：把「没配密钥」原样讲清楚', async () => {
    const err = await expectFailure(async () =>
      respondWith({
        status: 503,
        statusText: 'Service Unavailable',
        body: envelope(
          'qwen_not_configured',
          '未检测到 DASHSCOPE_API_KEY，无法调用通义千问。请在 backend/.env（或进程环境变量）中配置阿里云百炼 API Key 后重启服务；本服务不会用示例数据代替真实生成结果。',
        ),
      }),
    )
    expect(err.code).toBe('qwen_not_configured')
    expect(err.status).toBe(503)
    expect(err.message).toContain('未检测到 DASHSCOPE_API_KEY')
    expect(err.message).toContain('503')
    expect(err).toBeInstanceOf(Error) // 页面里 catch (err) 后读 message 的写法不用改
  })

  it('502 qwen_upstream_error：保留上游给的原因，不笼统说「服务异常」', async () => {
    const err = await expectFailure(async () =>
      respondWith({
        status: 502,
        statusText: 'Bad Gateway',
        body: envelope('qwen_upstream_error', '无法连接百炼服务（ConnectError）：All connection attempts failed；当前出站方式：经代理 127.0.0.1:7890'),
      }),
    )
    expect(err.code).toBe('qwen_upstream_error')
    expect(err.status).toBe(502)
    expect(err.message).toContain('经代理 127.0.0.1:7890')
  })

  it('422 invalid_request：带上字段级 details，方便定位是哪个参数不合法', async () => {
    const details = [{ loc: ['body', 'courseName'], msg: 'Value needed', type: 'missing' }]
    const err = await expectFailure(async () =>
      respondWith({
        status: 422,
        statusText: 'Unprocessable Entity',
        body: envelope('invalid_request', '请求参数不合法：Value needed', details),
      }),
    )
    expect(err.code).toBe('invalid_request')
    expect(err.status).toBe(422)
    expect(err.message).toContain('请求参数不合法')
    expect(err.details).toEqual(details)
  })

  it('500 internal_error：后端给了原因就转达，没给也不装作知道', async () => {
    const err = await expectFailure(async () =>
      respondWith({
        status: 500,
        statusText: 'Internal Server Error',
        body: envelope('internal_error', '服务内部错误：KeyError: chapters'),
      }),
    )
    expect(err.code).toBe('internal_error')
    expect(err.message).toContain('KeyError: chapters')
  })

  it('非 JSON 响应（网关 HTML 错误页）：仍有状态码与响应片段', async () => {
    const err = await expectFailure(async () =>
      respondWith({
        status: 502,
        statusText: 'Bad Gateway',
        contentType: 'text/html',
        body: '<html><head><title>502 Bad Gateway</title></head><body><center>nginx</center></body></html>',
      }),
    )
    expect(err.code).toBe('http_502')
    expect(err.status).toBe(502)
    expect(err.message).toContain('502 Bad Gateway')
    expect(err.message).toContain('nginx')
    expect(err.message).toContain('不是约定的错误结构')
  })

  it('JSON 但不是错误信封：退化成状态码提示，不抛解析异常', async () => {
    const err = await expectFailure(async () =>
      respondWith({ status: 503, statusText: 'Service Unavailable', body: '{"detail":"worker is busy"}' }),
    )
    expect(err.code).toBe('http_503')
    expect(err.message).toContain('503')
    expect(err.message).toContain('worker is busy')
  })

  it('网络断开 / 后端没起：说清是连不上，并保留原始错误', async () => {
    const cause = new TypeError('Failed to fetch')
    const err = await expectFailure(async () => {
      throw cause
    })
    expect(err.code).toBe('network_error')
    expect(err.status).toBe(0)
    expect(err.message).toContain(`${BASE}/notes/generate`)
    expect(err.message).toContain('Failed to fetch')
    expect(err.message).toContain('VITE_API_BASE')
    expect(err.cause).toBe(cause)
  })

  it('任何错误信息都不带请求头里的 token', async () => {
    const cases = [
      async () => respondWith({ status: 500, statusText: 'Internal Server Error', body: envelope('internal_error', 'boom') }),
      async () => {
        throw new TypeError('Failed to fetch')
      },
    ]
    for (const impl of cases) {
      const err = await expectFailure(impl)
      expect(err.message).not.toContain(TOKEN)
      expect(String(err.stack ?? '')).not.toContain(TOKEN)
    }
  })

  it('错误码非字符串 / 缺 message 时按状态码兜底', async () => {
    const err = await expectFailure(async () =>
      respondWith({ status: 502, statusText: 'Bad Gateway', body: '{"error":{"code":123,"message":""}}' }),
    )
    expect(err.code).toBe('http_502')
    expect(err.message).toContain('502')
  })
})

describe('正常路径与请求约定不受影响', () => {
  it('成功时仍返回解析后的 JSON，并带上 Accept / Authorization / Content-Type', async () => {
    const note = { id: 'note_1', title: '函数的极限' }
    const fetchMock = vi.fn((_url: string, _init: RequestInit) =>
      Promise.resolve(respondWith({ status: 200, body: JSON.stringify(note) })),
    )
    vi.stubGlobal('fetch', fetchMock)

    await expect(httpAiService.generateNote(REQUEST_BODY)).resolves.toEqual(note)

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(`${BASE}/notes/generate`)
    expect(init.method).toBe('POST')
    const headers = init.headers as Headers
    expect(headers.get('Accept')).toBe('application/json')
    expect(headers.get('Authorization')).toBe(`Bearer ${TOKEN}`)
    expect(headers.get('Content-Type')).toBe('application/json')
  })

  it('没配 VITE_API_BASE 时直接说明原因，不发请求', async () => {
    vi.stubEnv('VITE_API_BASE', '')
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    const err = await httpAiService.generateNote(REQUEST_BODY).catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).code).toBe('api_base_missing')
    expect((err as ApiError).message).toContain('未配置 VITE_API_BASE')
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
