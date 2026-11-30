"""课堂音频上传入口（第四阶段）。

POST /api/v1/asr
    multipart: file（必填）、meta（UploadedFileMeta JSON，可选）、hint（可选）
    快速返回 {jobId, status: "uploaded", message}，随后由 BackgroundTasks
    完成 OSS 上传、Paraformer 异步提交与轮询；结果用 GET /jobs/{job_id} 查询。

真实模式下只接受 MP3 / WAV / M4A / AAC / OGG / FLAC，拒绝视频；
Mock 模式（VITE_USE_MOCK）完全不走这个接口。
"""

from __future__ import annotations

import asyncio
import json
import logging
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, File, Form, Request, UploadFile, status
from fastapi.responses import JSONResponse

from ..config import PARAFORMER_MAX_AUDIO_SECONDS, PARAFORMER_MAX_FILE_BYTES, Settings
from ..models.schemas import AsrJobCreated
from ..services import job_repository
from ..services.asr_pipeline import run_asr_job
from ..services.errors import (
    APIError,
    AudioTooLargeError,
    OSSNotConfiguredError,
    ParaformerNotConfiguredError,
    UnsupportedAudioError,
)
from ..services.quality import new_id

logger = logging.getLogger("apocnote.asr.api")

router = APIRouter(tags=["asr"])

# 与官方 Paraformer 支持的音频格式对齐；ApocNote 真实模式不接受视频。
AUDIO_EXTENSIONS = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac")
_AUDIO_MIME_BY_EXT = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
}
_ALLOWED_APPLICATION_MIME = {"application/ogg", "application/mp4", "application/octet-stream"}
_CHUNK = 1024 * 1024


def _parse_meta(raw: Optional[str]) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except ValueError as exc:
        raise APIError(
            "meta 必须是 JSON（UploadedFileMeta）",
            status_code=422,
            code="invalid_request",
        ) from exc
    if not isinstance(value, dict):
        raise APIError(
            "meta 必须是 JSON 对象（UploadedFileMeta）",
            status_code=422,
            code="invalid_request",
        )
    return value


def _validate_audio(
    settings: Settings,
    filename: str,
    content_type: str,
    meta: dict[str, Any],
) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in AUDIO_EXTENSIONS:
        raise UnsupportedAudioError(
            f"真实转写只支持 {', '.join(AUDIO_EXTENSIONS)} 音频文件，"
            f"收到 {suffix or '未知格式'}。不处理视频，也不做 FFmpeg 抽音轨。"
        )
    if meta.get("kind") == "video":
        raise UnsupportedAudioError("真实转写不接受视频文件，请先导出为音频。")
    mime = content_type.split(";", 1)[0].strip().lower()
    if mime.startswith("video/") and suffix != ".m4a":
        # 部分浏览器把 .m4a 标成 video/mp4，这是常见且可接受的
        raise UnsupportedAudioError("真实转写不接受视频 MIME 类型。")
    if mime and not mime.startswith("audio/") and mime not in _ALLOWED_APPLICATION_MIME:
        raise UnsupportedAudioError(
            f"文件类型 {mime} 不是受支持的音频类型（扩展名 {suffix}）。"
        )
    max_bytes = PARAFORMER_MAX_FILE_BYTES
    try:
        declared = int(meta.get("size") or 0)
    except (TypeError, ValueError):
        declared = 0
    if declared > max_bytes:
        raise AudioTooLargeError(
            f"文件超过 Paraformer 官方 2GB 上限（声明大小 {declared} 字节）。"
        )
    try:
        duration = float(meta.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0
    if duration > PARAFORMER_MAX_AUDIO_SECONDS:
        raise APIError(
            "音频时长超过 Paraformer 官方 12 小时上限；请拆分后再上传。",
            status_code=422,
            code="audio_too_long",
        )
    return suffix


async def _save_upload(file: UploadFile, suffix: str, job_id: str) -> tuple[str, int]:
    directory = Path(tempfile.gettempdir()) / "apocnote-asr"
    directory.mkdir(parents=True, exist_ok=True)
    fd, path = tempfile.mkstemp(prefix=f"{job_id}-", suffix=suffix, dir=directory)
    written = 0
    try:
        with open(fd, "wb") as out:
            while True:
                chunk = await file.read(_CHUNK)
                if not chunk:
                    break
                written += len(chunk)
                if written > PARAFORMER_MAX_FILE_BYTES:
                    raise AudioTooLargeError(
                        "文件超过 Paraformer 官方 2GB 上限，已中止上传。"
                    )
                out.write(chunk)
        if written == 0:
            raise APIError(
                "音频文件为空，请重新选择。",
                status_code=422,
                code="empty_audio_file",
            )
        return path, written
    except Exception:
        Path(path).unlink(missing_ok=True)
        raise


@router.post(
    "/asr",
    response_model=AsrJobCreated,
    status_code=status.HTTP_202_ACCEPTED,
    summary="上传课堂音频并异步转写（Paraformer 华北2 北京）",
)
async def submit_asr(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    meta: Optional[str] = Form(default=None),
    hint: Optional[str] = Form(default=None),
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    oss = request.app.state.oss
    asr = request.app.state.asr

    # 先做配置检查：缺 Key / Workspace 时明确告诉用户要填什么，绝不发请求、绝不使用假数据
    if not settings.oss_configured:
        missing = settings.oss_missing_env
        raise OSSNotConfiguredError(
            "OSS 未配置，无法接收课堂音频（不会保存到本地冒充上传）。"
            f"请在 backend/.env 填写：{', '.join(missing)}。"
        )
    if not settings.bailian_configured:
        missing = settings.bailian_missing_env
        raise ParaformerNotConfiguredError(
            "Paraformer 真实转写未配置（不会返回模拟转写）。"
            f"请在 backend/.env 填写：{', '.join(missing)}。"
            "API Key 必须是华北2（北京）地域；Workspace ID 从百炼控制台复制。"
        )

    metadata = _parse_meta(meta)
    original_name = Path(file.filename or metadata.get("name") or "classroom").name
    content_type = (file.content_type or str(metadata.get("type") or "")).strip()
    suffix = _validate_audio(settings, original_name, content_type, metadata)
    if not content_type or content_type == "application/octet-stream":
        content_type = _AUDIO_MIME_BY_EXT.get(suffix, "application/octet-stream")

    job_id = new_id("job")
    try:
        temp_path, size = await _save_upload(file, suffix, job_id)
    finally:
        await file.close()

    def _create() -> None:
        with request.app.state.db.session_factory() as session:
            job_repository.create_job(
                session,
                job_id,
                kind="asr_note",
                original_filename=original_name,
                file_size=size,
                file_type=content_type,
            )

    try:
        await asyncio.to_thread(_create)
    except Exception:
        Path(temp_path).unlink(missing_ok=True)
        raise
    background_tasks.add_task(
        run_asr_job,
        job_id=job_id,
        temp_path=temp_path,
        object_suffix=suffix,
        content_type=content_type,
        db=request.app.state.db,
        oss=oss,
        asr=asr,
        timeout_seconds=settings.paraformer_timeout_seconds,
        poll_interval_seconds=settings.paraformer_poll_interval_seconds,
        signed_url_ttl_seconds=settings.oss_signed_url_ttl_seconds,
    )
    logger.info(
        "已接收课堂音频 job=%s size=%s bytes type=%s hint=%s",
        job_id,
        size,
        content_type,
        (hint or "")[:80],
    )
    body = AsrJobCreated(
        job_id=job_id,
        status="uploaded",
        message=(
            f"已接收《{original_name}》，正在上传至 OSS 并提交 Paraformer。"
            f"请用 GET /api/v1/jobs/{job_id} 轮询进度。"
        ),
    )
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content=body.model_dump(mode="json", by_alias=True),
    )


__all__ = ["AUDIO_EXTENSIONS", "router"]