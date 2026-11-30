"""通义千问（阿里云百炼）调用封装。

- 千问只能从后端调用，密钥只来自环境变量 DASHSCOPE_API_KEY；
  前端永远拿不到 key，也拿不到任何「后端替你猜」的假数据。
- 走百炼的 OpenAI 兼容端点：POST {DASHSCOPE_BASE_URL}/chat/completions，
  response_format={"type": "json_object"} 强制结构化输出，
  返回内容再交给 NoteDraft（Pydantic）校验。
- 超时 / 鉴权失败 / 限流 / 网络错误 / 非 JSON / 校验不通过，全部映射成明确异常。
- 本模块 **没有任何 Mock 分支**：调用失败就是失败，不会返回内置示例笔记。

transport 参数只给 pytest 用（httpx.MockTransport），生产代码不传，走真实网络。
"""

from __future__ import annotations

import logging
from typing import Any, Optional

import httpx

from ..config import Settings, get_settings
from .errors import (
    QwenAuthError,
    QwenNotConfiguredError,
    QwenOutputInvalidError,
    QwenProxyError,
    QwenRateLimitError,
    QwenTimeoutError,
    QwenUpstreamError,
)
from .llm_common import FENCE_RE, parse_json_object  # noqa: F401  FENCE_RE 保留给旧引用
from .proxy_env import describe_proxy, resolve_proxy

logger = logging.getLogger("apocnote.qwen")


def extract_json_object(raw: str) -> dict[str, Any]:
    """解析模型返回的 JSON（Qwen 错误码版本）。"""
    return parse_json_object(raw, QwenOutputInvalidError)


class QwenClient:
    provider = "qwen"
    display_name = "通义千问"
    output_invalid_error = QwenOutputInvalidError

    def __init__(
        self,
        settings: Optional[Settings] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._transport = transport
        self._client: Optional[httpx.AsyncClient] = None

    # -------------------------------------------------------------- 生命周期

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            kwargs: dict[str, object] = {
                "timeout": httpx.Timeout(self.settings.qwen_timeout_seconds, connect=15.0),
            }
            if self._transport is not None:
                # 只给 pytest 用：MockTransport 自己应答，不涉及网络与代理
                kwargs["transport"] = self._transport
            else:
                # 生产路径：代理由我们自己解析后显式传入，并关掉 trust_env。
                # 原因见 services/proxy_env.py —— httpx 0.28.1 解析 NO_PROXY 里的
                # 「[::1]」会在构造客户端时抛 InvalidURL，看起来像连不上百炼。
                target = self.settings.chat_completions_url
                kwargs["trust_env"] = False
                proxy = resolve_proxy(target)
                if proxy:
                    kwargs["proxy"] = proxy
                logger.info("Qwen 出站：%s", describe_proxy(target))
            try:
                self._client = httpx.AsyncClient(**kwargs)
            except (httpx.InvalidURL, ValueError, ImportError) as exc:
                # 代理地址本身写坏了（端口非数字、scheme 不认识、SOCKS 缺 socksio…），
                # 请求根本没发出去 —— 不是密钥问题，也不是百炼的问题。
                raise QwenProxyError(self._proxy_broken_message(exc)) from exc
        return self._client

    def _proxy_broken_message(self, exc: Exception) -> str:
        target = self.settings.chat_completions_url
        hint = " 请检查 HTTP_PROXY / HTTPS_PROXY / ALL_PROXY 的写法。"
        if isinstance(exc, ImportError):
            hint = " 当前代理是 SOCKS 类型，需要安装 socksio（pip install socksio）或改用 http:// 代理。"
        elif isinstance(exc, httpx.InvalidURL):
            hint = " 常见写法问题：端口不是数字、IPv6 方括号没闭合（如 http://[::1）。"
        return (
            f"本机代理配置不可用（{type(exc).__name__}），请求没有发出，"
            f"这与 DASHSCOPE_API_KEY 无关。{hint}"
            f"当前出站方式：{describe_proxy(target)}。原始错误：{exc}"
        )

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # -------------------------------------------------------------- 元信息

    @property
    def model_name(self) -> str:
        return self.settings.qwen_model

    @property
    def repair_retries(self) -> int:
        return self.settings.qwen_repair_retries

    # -------------------------------------------------------------- 调用

    def require_configured(self) -> str:
        key = self.settings.dashscope_api_key.strip()
        if not key:
            raise QwenNotConfiguredError(
                "未检测到 DASHSCOPE_API_KEY，无法调用通义千问。"
                "请在 backend/.env（或进程环境变量）中配置阿里云百炼 API Key 后重启服务；"
                "本服务不会用示例数据代替真实生成结果。"
            )
        return key

    async def complete_json(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        """调用千问，返回已解析的 JSON 对象（不做业务校验）。"""
        api_key = self.require_configured()
        payload = {
            "model": self.settings.qwen_model,
            "messages": messages,
            "response_format": {"type": "json_object"},
            "temperature": self.settings.qwen_temperature,
            "max_tokens": self.settings.qwen_max_tokens,
            "stream": False,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        target = self.settings.chat_completions_url
        client = await self._http()
        try:
            response = await client.post(target, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise QwenTimeoutError(
                f"调用通义千问超时（{self.settings.qwen_timeout_seconds:.0f}s）。"
                "可稍后重试，或调大 QWEN_TIMEOUT_SECONDS / 缩短转录文本。"
            ) from exc
        except (httpx.ProxyError, httpx.InvalidURL) as exc:
            raise QwenProxyError(
                f"代理不可用（{type(exc).__name__}），请求没能到达百炼。"
                f"这是本机网络 / 代理配置问题，与 DASHSCOPE_API_KEY 无关；当前出站方式：{describe_proxy(target)}。"
                f"原始错误：{exc}"
            ) from exc
        except httpx.NetworkError as exc:
            raise QwenUpstreamError(
                f"无法连接百炼服务（{type(exc).__name__}）：{exc}；当前出站方式：{describe_proxy(target)}"
            ) from exc
        except httpx.HTTPError as exc:
            raise QwenUpstreamError(
                f"调用百炼失败：{type(exc).__name__}: {exc}；当前出站方式：{describe_proxy(target)}"
            ) from exc

        self._raise_for_status(response)
        try:
            body = response.json()
        except ValueError as exc:
            raise QwenUpstreamError("百炼返回了非 JSON 响应", details={"head": response.text[:200]}) from exc

        content = self._extract_content(body)
        usage = body.get("usage") or {}
        logger.info(
            "qwen ok model=%s status=%s tokens=%s/%s",
            self.settings.qwen_model,
            response.status_code,
            usage.get("prompt_tokens"),
            usage.get("completion_tokens"),
        )
        return extract_json_object(content)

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
            raise QwenAuthError(
                "通义千问鉴权失败：DASHSCOPE_API_KEY 无效、已过期或无权访问该模型。"
                f"请核对密钥与 QWEN_MODEL（当前模型：{self.settings.qwen_model}）。"
                + (f" 上游信息：{upstream}" if upstream else ""),
                details={"upstreamStatus": code},
            )
        if code == 429:
            retry_after = response.headers.get("retry-after")
            raise QwenRateLimitError(
                "通义千问限流：请求过于频繁或额度不足，请稍后重试。"
                + (f" 上游建议 {retry_after}s 后重试。" if retry_after else "")
                + (f" 上游信息：{upstream}" if upstream else ""),
                headers={"Retry-After": retry_after} if retry_after else None,
                details={"upstreamStatus": code},
            )
        if code >= 500:
            raise QwenUpstreamError(
                f"百炼服务端异常（HTTP {code}），请稍后重试。" + (f" 上游信息：{upstream}" if upstream else ""),
                details={"upstreamStatus": code},
            )
        raise QwenUpstreamError(
            f"通义千问调用失败（HTTP {code}）。" + (f" 上游信息：{upstream}" if upstream else ""),
            details={"upstreamStatus": code},
        )

    @staticmethod
    def _extract_content(body: dict[str, Any]) -> str:
        choices = body.get("choices") or []
        if not choices:
            raise QwenOutputInvalidError(
                "百炼响应里没有 choices", details={"keys": list(body.keys()), "requestId": body.get("request_id")}
            )
        choice = choices[0] or {}
        message = choice.get("message") or {}
        content = message.get("content")
        if isinstance(content, list):  # 兼容多模态数组形式
            content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
        if not content:
            raise QwenOutputInvalidError(
                "百炼返回内容为空",
                details={"finishReason": choice.get("finish_reason"), "requestId": body.get("request_id")},
            )
        if choice.get("finish_reason") == "length":
            raise QwenOutputInvalidError(
                "模型输出被 max_tokens 截断，JSON 不完整。请调大 QWEN_MAX_TOKENS 或缩短转录文本。",
                details={"finishReason": "length"},
            )
        return str(content)
