"""ASR 后台流水线：临时文件 → OSS → Paraformer → 持久化转写结果。

用 FastAPI BackgroundTasks 驱动；每一步都写入 SQLite，进程重启后由
job_repository.recover_inflight_jobs() 如实标记 failed，不假装还在运行。
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

from ..database import Database
from ..services import job_repository
from .asr_service import AsrClient, AsrTaskSnapshot, map_transcription_payload
from .errors import (
    APIError,
    ASREmptyTranscriptError,
    ASRResponseInvalidError,
    ASRTaskFailedError,
    ASRTimeoutError,
    OSSUploadError,
)
from .oss_service import OssClient, build_object_key, cleanup_object

logger = logging.getLogger("apocnote.asr.pipeline")

SleepFn = Callable[[float], Awaitable[None]]
ClockFn = Callable[[], float]


def _record(job_id: str, **fields: object) -> None:
    logger.debug("job=%s %s", job_id, fields)


def _fail(db: Database, job_id: str, code: str, message: str, stage: str = "upload") -> None:
    with db.session_factory() as session:
        job_repository.fail_job(session, job_id, code=code, message=message, stage=stage)
    logger.warning("ASR 任务失败 job=%s code=%s：%s", job_id, code, message)


async def run_asr_job(
    *,
    job_id: str,
    temp_path: str,
    object_suffix: str,
    content_type: str,
    db: Database,
    oss: OssClient,
    asr: AsrClient,
    timeout_seconds: float,
    poll_interval_seconds: float,
    signed_url_ttl_seconds: int,
    sleep: SleepFn = asyncio.sleep,
    clock: ClockFn = time.monotonic,
) -> None:
    """执行一条 ASR 任务。任何异常都会落成 failed + 明确原因，绝不留下假成功。"""
    object_key = ""
    stage = "upload"
    try:
        with db.session_factory() as session:
            job_repository.update_job(
                session,
                job_id,
                status=job_repository.STATUS_UPLOADING,
                current_stage="upload",
                progress=None,
                stage_percent=None,
            )
        object_key = build_object_key(object_suffix)
        try:
            await asyncio.to_thread(oss.upload_file, temp_path, object_key, content_type)
        except Exception as exc:
            raise OSSUploadError(
                f"上传课堂音频到 OSS 失败：{type(exc).__name__}: {str(exc)[:300]}"
            ) from exc
        with db.session_factory() as session:
            job_repository.update_job(
                session,
                job_id,
                oss_object_key=object_key,
                status=job_repository.STATUS_SUBMITTING,
                current_stage="transcribe",
                progress=None,
                stage_percent=None,
            )
        _record(job_id, event="oss_uploaded")

        try:
            file_url = await asyncio.to_thread(
                oss.signed_url, object_key, signed_url_ttl_seconds
            )
        except Exception as exc:
            raise OSSUploadError(
                f"生成 OSS 临时签名 URL 失败：{type(exc).__name__}: {str(exc)[:300]}"
            ) from exc
        if not file_url.lower().startswith(("http://", "https://")):
            raise OSSUploadError("OSS 返回的签名 URL 不是 HTTP(S) 地址。")

        stage = "transcribe"
        task_id = await asr.submit(file_url)
        with db.session_factory() as session:
            job_repository.update_job(
                session,
                job_id,
                asr_task_id=task_id,
                status=job_repository.STATUS_TRANSCRIBING,
                current_stage="transcribe",
                progress=None,
                stage_percent=None,
            )
        _record(job_id, event="asr_submitted", task_id=task_id)

        snapshot = await _wait_for_task(
            job_id=job_id,
            task_id=task_id,
            asr=asr,
            timeout_seconds=timeout_seconds,
            poll_interval_seconds=poll_interval_seconds,
            sleep=sleep,
            clock=clock,
        )
        url = _transcription_url(snapshot)
        payload = await asr.download_transcript(url)
        transcript = map_transcription_payload(payload)
        with db.session_factory() as session:
            job_repository.save_transcript(session, job_id, transcript)
        _record(job_id, event="transcript_saved", segments=len(transcript.segments))
    except APIError as exc:
        _fail(db, job_id, exc.code, exc.message, stage=stage)
    except asyncio.CancelledError:
        _fail(db, job_id, "job_cancelled", "任务被服务端取消，未完成。", stage=stage)
        raise
    except Exception as exc:  # 兜底：绝不让后台异常悄悄结束
        logger.exception("ASR 任务未处理异常 job=%s", job_id)
        # 异常原文可能带本地路径 / 上游响应，只写日志，任务里保存固定提示。
        _fail(
            db,
            job_id,
            "asr_internal_error",
            "处理失败：服务内部错误，请稍后重试；如反复失败请重新上传。",
            stage=stage,
        )
    finally:
        # 临时文件一定删；OSS 临时音频尽力删，失败只记日志（不影响已完成的转写）
        try:
            Path(temp_path).unlink(missing_ok=True)
        except Exception as exc:  # pragma: no cover
            logger.warning("临时文件删除失败 job=%s: %s", job_id, exc)
        if object_key:
            cleanup_object(oss, object_key, job_id)


async def _wait_for_task(
    *,
    job_id: str,
    task_id: str,
    asr: AsrClient,
    timeout_seconds: float,
    poll_interval_seconds: float,
    sleep: SleepFn,
    clock: ClockFn,
) -> AsrTaskSnapshot:
    """按配置间隔轮询，不使用高频重试；总超时后如实失败。"""
    deadline = clock() + max(1.0, timeout_seconds)
    last_status = ""
    while True:
        snapshot = await asr.fetch(task_id)
        if snapshot.status != last_status:
            logger.info("Paraformer 状态 job=%s task=%s -> %s", job_id, task_id, snapshot.status)
            last_status = snapshot.status
        if snapshot.status == "SUCCEEDED":
            return snapshot
        if snapshot.status == "FAILED":
            detail = _failure_detail(snapshot)
            raise ASRTaskFailedError(
                f"Paraformer 任务失败：{detail or '上游未给出原因'}",
                details={"taskId": task_id},
            )
        remaining = deadline - clock()
        if remaining <= 0:
            raise ASRTimeoutError(
                f"等待 Paraformer 超过 {int(timeout_seconds)} 秒仍未完成，任务按超时失败处理。"
            )
        await sleep(min(poll_interval_seconds, remaining))


def _failure_detail(snapshot: AsrTaskSnapshot) -> str:
    parts: list[str] = []
    if snapshot.code:
        parts.append(snapshot.code)
    if snapshot.message:
        parts.append(snapshot.message)
    for result in snapshot.results:
        if result.subtask_status and result.subtask_status != "SUCCEEDED":
            if result.code:
                parts.append(result.code)
            if result.message:
                parts.append(result.message)
    return "；".join(parts)


def _transcription_url(snapshot: AsrTaskSnapshot) -> str:
    """顶层 SUCCEEDED 不代表子任务成功：逐个检查 results[].subtask_status。"""
    if not snapshot.results:
        raise ASRResponseInvalidError(
            "Paraformer 任务显示成功，但 results 为空，无法取得转写结果。"
        )
    failed = [r for r in snapshot.results if r.subtask_status != "SUCCEEDED"]
    if failed:
        detail = "；".join(
            f"{r.code or 'subtask_failed'}: {r.message or '未说明'}" for r in failed
        )
        raise ASRTaskFailedError(
            f"Paraformer 顶层任务成功，但子任务失败：{detail}",
            details={"failedSubtasks": len(failed), "totalSubtasks": len(snapshot.results)},
        )
    for result in snapshot.results:
        if result.transcription_url:
            return result.transcription_url
    raise ASREmptyTranscriptError(
        "Paraformer 任务成功，但没有返回 transcription_url；不会用示例转写代替。"
    )


__all__ = ["run_asr_job"]