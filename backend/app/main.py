"""FastAPI 应用入口。

启动：
    cd backend && uvicorn app.main:app --reload --port 8000
接口前缀固定 /api/v1，与前端 httpAiService 的 VITE_API_BASE 约定一致：
    VITE_API_BASE=http://localhost:8000/api/v1
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import Settings, get_settings
from .database import Database
from .routers import asr as asr_router
from .routers import health as health_router
from .routers import jobs as jobs_router
from .routers import notes as notes_router
from .routers import video as video_router
from .services import job_repository
from .services.ai_client import build_ai_client
from .services.asr_service import AsrClient, ParaformerService
from .services.errors import register_exception_handlers
from .services.oss_service import OssClient, OssService, cleanup_object
from .services.video_service import cleanup_stale_temp_files

logger = logging.getLogger("apocnote.main")

OPENAPI_TAGS = [
    {"name": "health", "description": "服务与配置状态（含当前 AI 提供商 / ASR / OSS）"},
    {"name": "asr", "description": "课堂音频上传与 Paraformer 异步转写"},
    {"name": "video", "description": "课堂视频上传、FFmpeg 音轨提取与现有 ASR 链路复用"},
    {"name": "notes", "description": "笔记生成 / 读取 / 编辑保存"},
    {"name": "jobs", "description": "持久化任务状态与转写结果"},
]


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )


def create_app(
    settings: Optional[Settings] = None,
    transport: Optional[object] = None,
    oss_service: Optional[OssClient] = None,
    asr_service: Optional[AsrClient] = None,
) -> FastAPI:
    """装配应用。

    transport 仅供测试注入 AI 的 httpx.MockTransport；
    oss_service / asr_service 用于测试注入内存实现，生产默认走真实 OSS / 百炼 SDK。
    """
    conf = settings or get_settings()
    configure_logging(conf.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = Database(conf.database_url)
        db.create_all()
        ai = build_ai_client(conf, transport=transport)  # type: ignore[arg-type]
        oss = oss_service or OssService(conf)
        asr = asr_service or ParaformerService(conf)
        app.state.db = db
        app.state.ai = ai
        app.state.oss = oss
        app.state.asr = asr

        # 重启恢复：先取待清理的 OSS 对象，再把所有未完成任务如实标记 failed
        with db.session_factory() as session:
            orphaned = job_repository.inflight_object_keys(session)
            recovered = job_repository.recover_inflight_jobs(session)
        if recovered:
            logger.warning("启动恢复：%s 个未完成任务已标记为 failed（server_restarted）", recovered)
        if conf.oss_configured:
            for orphan_job, object_key in orphaned:
                await asyncio.to_thread(cleanup_object, oss, object_key, orphan_job)

        # 进程被 kill / 崩溃时临时视频与 WAV 会残留：清理超过 24 小时的旧文件，
        # 失败只记日志，绝不阻止启动。
        try:
            stale_removed = await asyncio.to_thread(cleanup_stale_temp_files)
        except Exception:  # pragma: no cover - 主逻辑已逐文件兜底
            logger.warning("启动清理视频临时文件失败（不影响启动）", exc_info=True)
        else:
            if stale_removed:
                logger.info("启动清理：删除 %s 个超过 24 小时的视频临时文件", stale_removed)

        if not conf.ai_configured:
            logger.warning(
                "未配置 %s：/notes/generate 会返回 503 %s_not_configured，"
                "不会返回任何示例数据。请在 backend/.env 中填入对应提供商的密钥。",
                conf.ai_key_env_name,
                conf.ai_provider,
            )
        if not conf.oss_configured:
            logger.warning(
                "未配置 OSS（%s）：POST /asr 会返回 503 oss_not_configured，不会做本地假上传。",
                ", ".join(conf.oss_missing_env),
            )
        if not conf.bailian_configured:
            logger.warning(
                "未配置北京百炼（%s）：POST /asr 会返回 503 paraformer_not_configured，"
                "不会返回模拟转写。",
                ", ".join(conf.bailian_missing_env),
            )
        logger.info(
            "ApocNote 后端就绪 db=%s provider=%s model=%s asr=%s/%s region=%s",
            conf.database_url,
            ai.provider,
            ai.model_name,
            conf.paraformer_model,
            "configured" if conf.bailian_configured else "missing",
            conf.bailian_region,
        )
        try:
            yield
        finally:
            await asr.aclose()
            await ai.aclose()
            db.dispose()

    app = FastAPI(
        title="ApocNote 启示录-课迹后端",
        version=conf.app_version,
        description=(
            "课堂音频 / 视频 → （视频先由 FFmpeg 提取音轨）→ OSS → "
            "阿里云百炼 Paraformer（华北2 北京）→ DeepSeek / 通义千问结构化笔记 → "
            "课堂题目整理，任务落 SQLite。视频只提取音轨，不做画面理解；"
            "不包含登录、队列服务与视频网站解析。"
        ),
        lifespan=lifespan,
        openapi_tags=OPENAPI_TAGS,
    )
    app.state.settings = conf

    app.add_middleware(
        CORSMiddleware,
        allow_origins=conf.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-ApocNote-Job-Id"],
    )
    register_exception_handlers(app)

    prefix = conf.api_prefix
    app.include_router(health_router.router, prefix=prefix)
    app.include_router(asr_router.router, prefix=prefix)
    app.include_router(video_router.router, prefix=prefix)
    app.include_router(notes_router.router, prefix=prefix)
    app.include_router(jobs_router.router, prefix=prefix)

    @app.get("/", tags=["health"], summary="服务信息")
    def root() -> dict[str, object]:
        return {
            "name": conf.app_name,
            "version": conf.app_version,
            "docs": "/docs",
            "endpoints": [
                f"{prefix}/health",
                f"{prefix}/asr",
                f"{prefix}/asr/video",
                f"{prefix}/notes/generate",
                f"{prefix}/notes/{{note_id}}",
                f"{prefix}/notes",
                f"{prefix}/jobs/{{job_id}}",
                f"{prefix}/jobs/{{job_id}}/transcript",
            ],
            "contracts": {"note": "ClassNote (camelCase)", "classQuestions": "snake_case"},
            "aiProvider": conf.ai_provider,
            "aiModel": conf.ai_model,
            "aiConfigured": conf.ai_configured,
            "qwenConfigured": conf.qwen_configured,
            "asr": {
                "provider": "paraformer",
                "configured": conf.asr_configured,
                "bailianConfigured": conf.bailian_configured,
                "ossConfigured": conf.oss_configured,
                "region": conf.bailian_region,
                "model": conf.paraformer_model,
                "requestBaseUrl": conf.bailian_base_url,
            },
        }

    return app


app = create_app()

__all__ = ["app", "create_app"]

if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    _conf = get_settings()
    uvicorn.run("app.main:app", host=_conf.host, port=_conf.port, reload=True)
