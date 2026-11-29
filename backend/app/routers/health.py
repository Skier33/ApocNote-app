"""GET /api/v1/health —— 服务、数据库、AI 配置三方状态。

只报告「密钥是否已配置」与不可逆指纹，绝不返回密钥本身。
qwen 块始终描述 DashScope 配置（便于切换时对照），ai 块描述当前生效的提供商。
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Request

from ..deps import get_settings_state
from ..models.schemas import AIHealth, AsrHealth, HealthResponse, QwenHealth

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="健康检查")
def health(request: Request) -> HealthResponse:
    settings = get_settings_state(request)
    db = request.app.state.db
    db_ready = db.is_ready()
    configured = settings.qwen_configured
    ai_configured = settings.ai_configured
    return HealthResponse(
        status="ok" if db_ready and ai_configured else "degraded",
        app=settings.app_name,
        version=settings.app_version,
        time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        database={
            "ready": db_ready,
            "dialect": "sqlite",
            "path": settings.database_url.replace("sqlite:///", ""),
            "notes": db.count_notes() if db_ready else 0,
        },
        qwen=QwenHealth(
            configured=configured,
            model=settings.qwen_model,
            base_url=settings.dashscope_base_url,
            key_source="environment" if configured else "missing",
            key_fingerprint=settings.qwen_key_fingerprint(),
        ),
        ai=AIHealth(
            provider=settings.ai_provider,
            configured=ai_configured,
            model=settings.ai_model,
            base_url=settings.ai_base_url,
            key_source="environment" if ai_configured else "missing",
            key_fingerprint=settings.ai_key_fingerprint(),
        ),
        asr=AsrHealth(
            configured=settings.asr_configured,
            bailian_configured=settings.bailian_configured,
            oss_configured=settings.oss_configured,
            region=settings.bailian_region,
            model=settings.paraformer_model,
            request_base_url=settings.bailian_base_url,
            key_source="environment" if settings.bailian_configured else "missing",
        ),
    )
