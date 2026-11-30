"""课堂视频上传入口（Final 后增量）：只提取音轨，复用现有音频链路。

POST /api/v1/asr/video
    multipart: file（MP4 / MOV / M4V / WEBM）、meta（可选）、hint（可选）
    快速返回 {jobId, status: "uploaded"}；后台先用 FFmpeg 提取音轨，
    再复用 run_asr_job（OSS → Paraformer → 笔记生成）。

不做画面理解 / OCR，也不把视频原文件长期存入 OSS。
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import APIRouter, BackgroundTasks, File, Form, Request, UploadFile, status
from fastapi.responses import JSONResponse

from ..config import Settings
from ..database import Database
from ..models.schemas import AsrJobCreated
from ..services import job_repository
from ..services.errors import (
    APIError,
    FFmpegNotAvailableError,
    FFprobeNotAvailableError,
    OSSNotConfiguredError,
    ParaformerNotConfiguredError,
    VideoTooLargeError,
    VideoTooLongError,
)
from ..services.quality import new_id
from ..services.video_service import (
    ffmpeg_available,
    ffprobe_available,
    probe_video_duration,
    remove_temp_file,
    run_video_job,
    validate_video,
    video_content_type,
    video_temp_dir,
)
from .asr import _parse_meta

logger = logging.getLogger("apocnote.video.api")

router = APIRouter(tags=["video"])

_CHUNK = 1024 * 1024
# 取消后等待探测线程收尾的上限；线程仍在读文件时绝不 unlink，改为完成后再清理。
_PROBE_SETTLE_GRACE_SECONDS = 5.0


async def _save_video(
    file: UploadFile,
    suffix: str,
    job_id: str,
    max_bytes: int,
) -> tuple[str, int]:
    directory = video_temp_dir()
    fd, path = tempfile.mkstemp(prefix=f"{job_id}-", suffix=suffix, dir=directory)
    written = 0
    try:
        with open(fd, "wb") as out:
            while True:
                chunk = await file.read(_CHUNK)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    raise VideoTooLargeError(
                        f"视频超过 {max_bytes // (1024 * 1024)}MB 上限，已中止上传。"
                    )
                out.write(chunk)
        if written == 0:
            raise APIError(
                "视频文件为空，请重新选择。",
                status_code=422,
                code="empty_video_file",
            )
        return path, written
    except BaseException:
        # 包括请求取消：上传中断也要删除半截视频；统一走带重试的清理。
        remove_temp_file(path)
        raise


def _consume_future_exception(fut: "asyncio.Future[Any]") -> None:
    """线程池任务的异常由请求流程处理；这里只避免 "exception was never retrieved" 噪音。"""
    if not fut.cancelled():
        fut.exception()


async def _wait_thread_future(fut: "asyncio.Future[Any]", timeout: float) -> bool:
    """等待工作线程结束（有上限），返回是否已结束；不会取消线程。

    取消请求时 asyncio 会尝试取消正在 await 的 future，但线程池里的线程
    停不下来；这里统一用 shield 防止把 future 误标成 cancelled，
    否则 done() 会撒谎，导致 ffprobe 仍持有文件时就去 unlink。
    """
    if fut.done():
        return True
    try:
        await asyncio.wait_for(asyncio.shield(fut), timeout=timeout)
        return True
    except (asyncio.TimeoutError, asyncio.CancelledError):
        return fut.done()
    except Exception:
        return True


def _spawn_in_thread(action: Callable[[], None]) -> None:
    """在无法 await 的收尾路径上把动作丢进线程池（尽力而为）。"""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:  # pragma: no cover - 事件循环已关闭
        logger.warning("事件循环已关闭，取消后的清理未执行")
        return
    loop.run_in_executor(None, action)


async def _settle_then(
    work: "asyncio.Future[Any]",
    grace_seconds: float,
    action: Callable[[], None],
) -> None:
    """取消后的统一收尾：等线程结束再执行 action（删除 / 标记失败）。

    线程若在宽限期内结束，action 完成后才继续抛出 CancelledError；
    线程仍在跑（例如 ffprobe 还持有临时视频）时绝不先删文件，
    改为线程结束后再兜底执行。action 只执行一次，避免二次取消重复投递。
    """
    executed = False
    guard = threading.Lock()

    def once() -> None:
        nonlocal executed
        with guard:
            if executed:
                return
            executed = True
        action()

    if await _wait_thread_future(work, grace_seconds):
        try:
            await asyncio.shield(asyncio.to_thread(once))
            return
        except asyncio.CancelledError:
            _spawn_in_thread(once)
            raise
    work.add_done_callback(lambda _fut: _spawn_in_thread(once))


def _reap_unstarted_job(
    job_id: str,
    temp_path: str,
    db: Database,
    *,
    code: str = "job_cancelled",
    message: str = "请求已取消，任务未启动，请重新上传。",
) -> None:
    """收尾：job 若已落库但永远不会有 worker，标记 failed，再删临时视频。"""
    try:
        with db.session_factory() as session:
            record = job_repository.get_job(session, job_id)
            if record is not None and record.status not in job_repository.TERMINAL_STATUSES:
                job_repository.fail_job(
                    session, job_id, code=code, message=message, stage="upload"
                )
                logger.info("取消竞态：未启动的任务已标记 failed job=%s code=%s", job_id, code)
    except Exception:
        logger.exception("取消后标记任务失败出错 job=%s", job_id)
    finally:
        remove_temp_file(temp_path)


@router.post(
    "/asr/video",
    response_model=AsrJobCreated,
    status_code=status.HTTP_202_ACCEPTED,
    summary="上传课堂视频，提取音轨后复用 Paraformer 转写",
)
async def submit_video(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    meta: Optional[str] = Form(default=None),
    hint: Optional[str] = Form(default=None),
) -> JSONResponse:
    settings: Settings = request.app.state.settings
    oss = request.app.state.oss
    asr = request.app.state.asr

    if not settings.oss_configured:
        raise OSSNotConfiguredError(
            "OSS 未配置，无法接收课堂视频（不会保存到本地冒充上传）。"
            f"请在 backend/.env 填写：{', '.join(settings.oss_missing_env)}。"
        )
    if not settings.bailian_configured:
        raise ParaformerNotConfiguredError(
            "Paraformer 真实转写未配置（不会返回模拟转写）。"
            f"请在 backend/.env 填写：{', '.join(settings.bailian_missing_env)}。"
            "API Key 必须是华北2（北京）地域；Workspace ID 从百炼控制台复制。"
        )
    if not ffmpeg_available(settings.ffmpeg_path):
        raise FFmpegNotAvailableError(
            "服务器未安装 FFmpeg，视频音轨提取不可用。请在部署环境安装 FFmpeg 后重试；"
            "音频上传不受影响。"
        )
    if not ffprobe_available(settings.ffmpeg_path):
        raise FFprobeNotAvailableError(
            "服务器未安装 ffprobe，无法核实视频时长，视频入口不可用。"
            "请安装与 FFmpeg 配套的 ffprobe；音频上传不受影响。"
        )

    metadata = _parse_meta(meta)
    original_name = Path(file.filename or metadata.get("name") or "classroom-video").name
    content_type = (file.content_type or str(metadata.get("type") or "")).strip()
    suffix = validate_video(settings, original_name, content_type, metadata)
    content_type = video_content_type(suffix, content_type)

    job_id = new_id("job")
    try:
        temp_path, size = await _save_video(
            file, suffix, job_id, settings.video_max_file_bytes
        )
    finally:
        await file.close()

    loop = asyncio.get_running_loop()
    db = request.app.state.db

    # 探测时长放在独立线程里：取消时线程可能仍在读 temp_path，
    # 因此取消路径必须先等它结束（或延后）再删除临时视频。
    probe: "asyncio.Future[float]" = loop.run_in_executor(
        None, probe_video_duration, temp_path, settings.ffmpeg_path
    )
    probe.add_done_callback(_consume_future_exception)
    try:
        duration = await asyncio.shield(probe)
    except asyncio.CancelledError:
        await _settle_then(
            probe,
            _PROBE_SETTLE_GRACE_SECONDS,
            lambda: remove_temp_file(temp_path),
        )
        raise
    except BaseException:
        # 探测失败：线程已结束，直接清理临时视频，不创建任务。
        await asyncio.shield(asyncio.to_thread(remove_temp_file, temp_path))
        raise

    if duration > settings.video_max_duration_seconds:
        await asyncio.shield(asyncio.to_thread(remove_temp_file, temp_path))
        raise VideoTooLongError(
            f"视频时长超过 {settings.video_max_duration_seconds // 3600} 小时上限；"
            "请截取需要处理的片段，或先导出音频。"
        )

    def _create() -> None:
        with db.session_factory() as session:
            job_repository.create_job(
                session,
                job_id,
                kind="video_note",
                original_filename=original_name,
                file_size=size,
                file_type=content_type,
            )

    create: "asyncio.Future[None]" = loop.run_in_executor(None, _create)
    create.add_done_callback(_consume_future_exception)
    try:
        await asyncio.shield(create)
    except asyncio.CancelledError:
        # 线程可能已经把 job 写进库：标记 failed 再删临时视频，
        # 绝不留 uploaded 且没有 worker 的孤儿任务。
        await _settle_then(
            create,
            _PROBE_SETTLE_GRACE_SECONDS,
            lambda: _reap_unstarted_job(job_id, temp_path, db),
        )
        raise
    except BaseException:
        await _settle_then(
            create,
            _PROBE_SETTLE_GRACE_SECONDS,
            lambda: _reap_unstarted_job(
                job_id,
                temp_path,
                db,
                code="job_creation_failed",
                message="任务未能创建，请重新上传。",
            ),
        )
        raise

    # 从这里到 add_task 是同步代码：取消只在 await 处投递，
    # 因此不存在「job 已建好但后台任务永远不会被调度」的窗口。
    background_tasks.add_task(
        run_video_job,
        job_id=job_id,
        video_path=temp_path,
        db=request.app.state.db,
        oss=oss,
        asr=asr,
        timeout_seconds=settings.paraformer_timeout_seconds,
        poll_interval_seconds=settings.paraformer_poll_interval_seconds,
        signed_url_ttl_seconds=settings.oss_signed_url_ttl_seconds,
        ffmpeg_path=settings.ffmpeg_path,
        ffmpeg_timeout_seconds=settings.video_ffmpeg_timeout_seconds,
    )
    logger.info(
        "已接收课堂视频 job=%s size=%s bytes type=%s duration=%s hint=%s",
        job_id,
        size,
        content_type,
        int(duration),
        (hint or "")[:80],
    )
    body = AsrJobCreated(
        job_id=job_id,
        status="uploaded",
        message=(
            f"已接收《{original_name}》，正在提取音轨并提交 Paraformer。"
            f"请用 GET /api/v1/jobs/{job_id} 轮询进度。"
        ),
    )
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content=body.model_dump(mode="json", by_alias=True),
    )


__all__ = ["router"]
