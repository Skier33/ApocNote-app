"""DeepSeek（官方 API）调用封装。

- 只从后端调用，密钥只来自环境变量 DEEPSEEK_API_KEY；前端永远拿不到 key。
- 走 DeepSeek 官方 OpenAI 兼容端点：POST {DEEPSEEK_BASE_URL}/chat/completions
  （默认 https://api.deepseek.com），response_format={"type": "json_object"} 强制 JSON，
  返回内容再交给 NoteDraft（Pydantic）校验。
- 结构化抽取默认关闭思考模式（DEEPSEEK_THINKING=disabled）：更快、更省 token，
  且 temperature 只在非思考模式下生效。需要更强推理时可改成 enabled。
- 超时 / 鉴权失败 / 余额不足 / 限流 / 网络错误 / 非 JSON / 校验不通过，全部映射成明确异常。
- 本模块 **没有任何 Mock 分支**：调用失败就是失败，不会返回内置示例笔记。

transport 参数只给 pytest 用（httpx.MockTransport），生产代码不传，走真实网络。

接口文档核对（2026-11）：模型为 deepseek-flash / deepseek-v4-pro；
deepseek-chat、deepseek-reasoner 已于 2026-07-24 下线，因此不作为默认值。
"""

from __future__ import annotations

import logging
from typing import Any, Optional

import httpx

from ..config import Settings, get_settings
from .errors import (
    DeepSeekAuthError,
    DeepSeekInsufficientBalanceError,
    DeepSeekNotConfiguredError,
    DeepSeekOutputInvalidError,
    DeepSeekProxyError,
    DeepSeekRateLimitError,
    DeepSeekTimeoutError,
    DeepSeekUpstreamError,
)
from .llm_common import parse_json_object
from .proxy_env import describe_proxy, resolve_proxy

logger = logging.getLogger("apocnote.deepseek")


class DeepSeekClient:
    provider = "deepseek"
    display_name = "DeepSeek"
    output_invalid_error = DeepSeekOutputInvalidError

    def __init__(
        self,
        settings: Optional[Settings] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._transport = transport
        self._client: Optional[httpx.AsyncClient] = None

    # -------------------------------------------------------------- 元信息

    @property
    def model_name(self) -> str:
        return self.settings.deepseek_model

    @property
    def repair_retries(self) -> int:
        return self.settings.deepseek_repair_retries

    # -------------------------------------------------------------- 生命周期

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            kwargs: dict[str, object] = {
                "timeout": httpx.Timeout(self.settings.deepseek_timeout_seconds, connect=15.0),
            }
            if self._transport is not None:
                # 只给 pytest 用：MockTransport 自己应答，不涉及网络与代理
                kwargs["transport"] = self._transport
            else:
                # 生产路径：代理由我们自己解析后显式传入，并关掉 trust_env。
                # 原因见 services/proxy_env.py —— httpx 0.28.1 解析 NO_PROXY 里的
                # 「[::1]」会在构造客户端时抛 InvalidURL，看起来像连不上 DeepSeek。
                target = self.settings.deepseek_chat_completions_url
                kwargs["trust_env"] = False
                proxy = resolve_proxy(target)
                if proxy:
                    kwargs["proxy"] = proxy
                logger.info("DeepSeek 出站：%s", describe_proxy(target))
            try:
                self._client = httpx.AsyncClient(**kwargs)
            except (httpx.InvalidURL, ValueError, ImportError) as exc:
                # 代理地址本身写坏了，请求根本没发出去 —— 不是密钥问题，也不是 DeepSeek 的问题
                raise DeepSeekProxyError(self._proxy_broken_message(exc)) from exc
        return self._client

    def _proxy_broken_message(self, exc: Exception) -> str:
        target = self.settings.deepseek_chat_completions_url
        hint = " 请检查 HTTP_PROXY / HTTPS_PROXY / ALL_PROXY 的写法。"
        if isinstance(exc, ImportError):
            hint = " 当前代理是 SOCKS 类型，需要安装 socksio（pip install socksio）或改用 http:// 代理。"
        elif isinstance(exc, httpx.InvalidURL):
            hint = " 常见写法问题：端口不是数字、IPv6 方括号没闭合（如 http://[::1）。"
        return (
            f"本机代理配置不可用（{type(exc).__name__}），请求没有发出，"
            f"这与 DEEPSEEK_API_KEY 无关。{hint}"
            f"当前出站方式：{describe_proxy(target)}。原始错误：{exc}"
        )

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # -------------------------------------------------------------- 调用

    def require_configured(self) -> str:
        key = self.settings.deepseek_api_key.strip()
        if not key:
            raise DeepSeekNotConfiguredError(
                "未检测到 DEEPSEEK_API_KEY，无法调用 DeepSeek。"
                "请在 backend/.env（或进程环境变量）中配置 DeepSeek API Key，"
                "并确认 AI_PROVIDER=deepseek 后重启服务；本服务不会用示例数据代替真实生成结果。"
            )
        return key

    def _payload(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        return {
            "model": self.settings.deepseek_model,
            "messages": messages,
            "response_format": {"type": "json_object"},
            "temperature": self.settings.deepseek_temperature,
            "max_tokens": self.settings.deepseek_max_tokens,
            "stream": False,
            # DeepSeek 官方扩展：不传时默认开启思考模式，这里显式钉住配置值
            "thinking": {"type": self.settings.deepseek_thinking},
        }

    async def complete_json(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        """调用 DeepSeek，返回已解析的 JSON 对象（不做业务校验）。"""
        api_key = self.require_configured()
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        target = self.settings.deepseek_chat_completions_url
        client = await self._http()
        try:
            response = await client.post(target, json=self._payload(messages), headers=headers)
        except httpx.TimeoutException as exc:
            raise DeepSeekTimeoutError(
                f"调用 DeepSeek 超时（{self.settings.deepseek_timeout_seconds:.0f}s）。"
                "可稍后重试，或调大 DEEPSEEK_TIMEOUT_SECONDS / 缩短转录文本。"
            ) from exc
        except (httpx.ProxyError, httpx.InvalidURL) as exc:
            raise DeepSeekProxyError(
                f"代理不可用（{type(exc).__name__}），请求没能到达 DeepSeek。"
                f"这是本机网络 / 代理配置问题，与 DEEPSEEK_API_KEY 无关；当前出站方式：{describe_proxy(target)}。"
                f"原始错误：{exc}"
            ) from exc
        except httpx.NetworkError as exc:
            raise DeepSeekUpstreamError(
                f"无法连接 DeepSeek 服务（{type(exc).__name__}）：{exc}；当前出站方式：{describe_proxy(target)}"
            ) from exc
        except httpx.HTTPError as exc:
            raise DeepSeekUpstreamError(
                f"调用 DeepSeek 失败：{type(exc).__name__}: {exc}；当前出站方式：{describe_proxy(target)}"
            ) from exc

        self._raise_for_status(response)
        try:
            body = response.json()
        except ValueError as exc:
            raise DeepSeekUpstreamError(
                "DeepSeek 返回了非 JSON 响应", details={"head": response.text[:200]}
            ) from exc

        content = self._extract_content(body)
        usage = body.get("usage") or {}
        logger.info(
            "deepseek ok model=%s status=%s tokens=%s/%s",
            self.settings.deepseek_model,
            response.status_code,
            usage.get("prompt_tokens"),
            usage.get("completion_tokens"),
        )
        return parse_json_object(content, DeepSeekOutputInvalidError)

    # -------------------------------------------------------------- 内部

    def _raise_for_status(self, response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        upstream = ""
        try:
            data = response.json()
            err = data.get("error") if isinstance(data, dict) else None
            if isinstance(err, dict):
                upstream = str(err.get("message") or err.get("code") or "")
            elif isinstance(err, str):
                upstream = err
        except ValueError:
            upstream = response.text[:200]

        code = response.status_code
        if code in (401, 403):
            raise DeepSeekAuthError(
                "DeepSeek 鉴权失败：DEEPSEEK_API_KEY 无效、已过期或无权访问该模型。"
                f"请核对密钥与 DEEPSEEK_MODEL（当前模型：{self.settings.deepseek_model}）。"
                + (f" 上游信息：{upstream}" if upstream else ""),
                details={"upstreamStatus": code},
            )
        if code == 402:
            raise DeepSeekInsufficientBalanceError(
                "DeepSeek 账户余额不足（HTTP 402），请先到 platform.deepseek.com 充值后重试。"
                + (f" 上游信息：{upstream}" if upstream else ""),
                details={"upstreamStatus": code},
            )
        if code == 429:
            retry_after = response.headers.get("retry-after")
            raise DeepSeekRateLimitError(
                "DeepSeek 限流：请求过于频繁或并发过高，请稍后重试。"
                + (f" 上游建议 {retry_after}s 后重试。" if retry_after else "")
                + (f" 上游信息：{upstream}" if upstream else ""),
                headers={"Retry-After": retry_after} if retry_after else None,
                details={"upstreamStatus": code},
            )
        if code >= 500:
            raise DeepSeekUpstreamError(
                f"DeepSeek 服务端异常（HTTP {code}），请稍后重试。"
                + (f" 上游信息：{upstream}" if upstream else ""),
                details={"upstreamStatus": code},
            )
        if code in (400, 422):
            raise DeepSeekUpstreamError(
                f"DeepSeek 拒绝了请求（HTTP {code}），通常是模型名或参数不合法，"
                f"请核对 DEEPSEEK_MODEL（当前模型：{self.settings.deepseek_model}）。"
                + (f" 上游信息：{upstream}" if upstream else ""),
                details={"upstreamStatus": code},
            )
        raise DeepSeekUpstreamError(
            f"DeepSeek 调用失败（HTTP {code}）。" + (f" 上游信息：{upstream}" if upstream else ""),
            details={"upstreamStatus": code},
        )

    @staticmethod
    def _extract_content(body: dict[str, Any]) -> str:
        choices = body.get("choices") or []
        if not choices:
            raise DeepSeekOutputInvalidError(
                "DeepSeek 响应里没有 choices",
                details={"keys": list(body.keys()), "responseId": body.get("id")},
            )
        choice = choices[0] or {}
        message = choice.get("message") or {}
        content = message.get("content")
        finish_reason = choice.get("finish_reason")
        if finish_reason == "length":
            raise DeepSeekOutputInvalidError(
                "模型输出被 max_tokens 截断，JSON 不完整。请调大 DEEPSEEK_MAX_TOKENS 或缩短转录文本。",
                details={"finishReason": finish_reason},
            )
        if finish_reason == "content_filter":
            raise DeepSeekOutputInvalidError(
                "DeepSeek 内容安全策略拦截了本次输出，未生成笔记。可调整转录内容后重试。",
                details={"finishReason": finish_reason},
            )
        if finish_reason in ("insufficient_system_resource", "aborted"):
            raise DeepSeekUpstreamError(
                f"DeepSeek 服务端未能完成本次生成（finish_reason={finish_reason}），请稍后重试。",
                details={"finishReason": finish_reason},
            )
        text = content if isinstance(content, str) else ""
        if not text.strip():
            # 官方文档：JSON 模式下无法识别的输出会被替换成空格，content 可能看似为空
            raise DeepSeekOutputInvalidError(
                "DeepSeek 返回内容为空（JSON 模式下非 JSON 内容会被替换成空格），"
                "通常是模型没有按要求输出 JSON 或输出被截断；可重试或缩短转录文本。",
                details={"finishReason": finish_reason, "responseId": body.get("id")},
            )
        return text