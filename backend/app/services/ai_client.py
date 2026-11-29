"""统一 AI 客户端接口与工厂。

业务代码（note_service / 路由）只依赖这里的 AIClient 协议，不关心背后是
通义千问还是 DeepSeek；具体实现由 AI_PROVIDER 决定，装配只在 create_app 里做一次。
"""

from __future__ import annotations

from typing import Any, Optional, Protocol

import httpx

from ..config import Settings
from .deepseek_service import DeepSeekClient
from .errors import ModelOutputInvalidError
from .qwen_service import QwenClient


class AIClient(Protocol):
    """笔记生成只需要这几个能力，QwenClient / DeepSeekClient 都满足。"""

    settings: Settings
    provider: str
    display_name: str
    # 纠错重试耗尽、或 Pydantic 校验失败时对外抛出的具体错误类
    output_invalid_error: type[ModelOutputInvalidError]

    @property
    def model_name(self) -> str: ...

    @property
    def repair_retries(self) -> int: ...

    def require_configured(self) -> str: ...

    async def complete_json(self, messages: list[dict[str, str]]) -> dict[str, Any]: ...

    async def aclose(self) -> None: ...


def build_ai_client(
    settings: Settings,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> AIClient:
    """按 AI_PROVIDER 装配客户端；transport 仅供测试注入 MockTransport。"""
    if settings.ai_provider == "deepseek":
        return DeepSeekClient(settings, transport=transport)
    return QwenClient(settings, transport=transport)


__all__ = ["AIClient", "build_ai_client"]