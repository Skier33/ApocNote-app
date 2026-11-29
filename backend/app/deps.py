"""路由依赖：统一从 app.state 取配置 / 数据库 / AI 客户端。

AI 客户端可能是 QwenClient 或 DeepSeekClient，由 AI_PROVIDER 决定；
路由只依赖 services.ai_client.AIClient 协议，不关心具体提供商。

这样测试可以用自己的临时库和 httpx.MockTransport 组装整个 app，
生产代码与测试代码走的是同一套装配路径。
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

from fastapi import Request
from sqlalchemy.orm import Session

if TYPE_CHECKING:  # pragma: no cover
    from .config import Settings
    from .services.ai_client import AIClient


def get_settings_state(request: Request) -> "Settings":
    return request.app.state.settings  # type: ignore[no-any-return]


def get_ai(request: Request) -> "AIClient":
    return request.app.state.ai  # type: ignore[no-any-return]


def get_db(request: Request) -> Iterator[Session]:
    db = request.app.state.db
    session = db.session_factory()
    try:
        yield session
    finally:
        session.close()
