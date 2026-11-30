"""持久化任务仓库（SQLite `jobs` 表）。

第四阶段的一条任务贯穿：uploaded → uploading_to_oss → submitting_asr →
transcribing → generating_note → extracting_questions → completed；
任何一步失败都落成 failed + error_code/error_message，进程重启后仍能查到。

第二阶段的内存 job_store 继续服务「只有 /notes/generate、没有音频」的旧调用，
两者在 GET /jobs/{job_id} 里合并：先查数据库，再回退内存。
"""

from __future__ import annotations

import json
import time
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.db import JobRecord
from ..models.schemas import JobView, TranscribeResult

# 任务状态（与 JobRecord.status 注释、前端 JobStatus 保持一致）
STATUS_UPLOADED = "uploaded"
STATUS_EXTRACTING_AUDIO = "extracting_audio"
STATUS_UPLOADING = "uploading_to_oss"
STATUS_SUBMITTING = "submitting_asr"
STATUS_TRANSCRIBING = "transcribing"
STATUS_GENERATING_NOTE = "generating_note"
STATUS_EXTRACTING = "extracting_questions"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"

IN_FLIGHT_STATUSES = (
    STATUS_UPLOADED,
    STATUS_EXTRACTING_AUDIO,
    STATUS_UPLOADING,
    STATUS_SUBMITTING,
    STATUS_TRANSCRIBING,
    STATUS_GENERATING_NOTE,
    STATUS_EXTRACTING,
)
TERMINAL_STATUSES = (STATUS_COMPLETED, STATUS_FAILED)

# 状态 → 前端五个阶段索引（0 upload | 1 transcribe | 2 analyze | 3 compose | 4 done）
_STAGE_INDEX = {
    STATUS_UPLOADED: 0,
    STATUS_EXTRACTING_AUDIO: 0,
    STATUS_UPLOADING: 0,
    STATUS_SUBMITTING: 1,
    STATUS_TRANSCRIBING: 1,
    STATUS_GENERATING_NOTE: 2,
    STATUS_EXTRACTING: 3,
    STATUS_COMPLETED: 4,
    STATUS_FAILED: 0,
}


def now_ms() -> int:
    return int(time.time() * 1000)


def create_job(
    session: Session,
    job_id: str,
    *,
    kind: str = "asr_note",
    original_filename: str = "",
    file_size: int = 0,
    file_type: str = "",
) -> JobRecord:
    now = now_ms()
    record = JobRecord(
        job_id=job_id,
        kind=kind,
        status=STATUS_UPLOADED,
        current_stage="upload",
        progress=0,
        stage_percent=0,
        original_filename=original_filename,
        file_size=file_size,
        file_type=file_type,
        oss_object_key="",
        asr_task_id="",
        transcript=None,
        note_id=None,
        error_code=None,
        error_message=None,
        created_at=now,
        updated_at=now,
    )
    session.add(record)
    session.commit()
    return record


def get_job(session: Session, job_id: str) -> Optional[JobRecord]:
    return session.get(JobRecord, job_id)


def update_job(session: Session, job_id: str, **fields: Any) -> Optional[JobRecord]:
    """更新显式字段并刷新 updated_at；未知字段直接忽略，避免写坏表结构。"""
    record = session.get(JobRecord, job_id)
    if record is None:
        return None
    allowed = {
        "status",
        "current_stage",
        "progress",
        "stage_percent",
        "original_filename",
        "file_size",
        "file_type",
        "oss_object_key",
        "asr_task_id",
        "transcript",
        "note_id",
        "error_code",
        "error_message",
    }
    for key, value in fields.items():
        if key in allowed:
            setattr(record, key, value)
    record.updated_at = now_ms()
    session.commit()
    return record


def fail_job(
    session: Session,
    job_id: str,
    *,
    code: str,
    message: str,
    stage: Optional[str] = None,
) -> Optional[JobRecord]:
    fields: dict[str, Any] = {
        "status": STATUS_FAILED,
        "error_code": code,
        "error_message": message,
        "progress": None,
        "stage_percent": None,
    }
    if stage:
        fields["current_stage"] = stage
    return update_job(session, job_id, **fields)


def save_transcript(session: Session, job_id: str, transcript: TranscribeResult) -> Optional[JobRecord]:
    return update_job(
        session,
        job_id,
        transcript=json.dumps(transcript.model_dump(mode="json", by_alias=True), ensure_ascii=False),
        status=STATUS_GENERATING_NOTE,
        current_stage="note",
        progress=None,
        stage_percent=100,
    )


def load_transcript(record: JobRecord) -> Optional[TranscribeResult]:
    if not record.transcript:
        return None
    try:
        payload = json.loads(record.transcript)
        return TranscribeResult.model_validate(payload)
    except (ValueError, TypeError):
        return None


def job_view(record: JobRecord) -> JobView:
    status = record.status
    error_message = record.error_message
    return JobView(
        job_id=record.job_id,
        kind=record.kind,
        status=status,  # type: ignore[arg-type]
        current_stage=record.current_stage,
        progress=record.progress,
        stage_percent=record.stage_percent,
        original_filename=record.original_filename,
        file_size=record.file_size,
        file_type=record.file_type,
        error_code=record.error_code,
        error_message=error_message,
        stage_index=_STAGE_INDEX.get(status, 0),
        percent=record.progress,
        logs=[],
        error=error_message,
        note_id=record.note_id,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def recover_inflight_jobs(session: Session, reason: str = "server_restarted") -> int:
    """启动时把「进程内已中断」的任务标记为失败。

    后台任务没有持久化队列，进程重启后无法恢复；如实标记 failed，
    绝不把半截任务留在 transcribing 让前端以为还在跑。
    """
    rows = session.scalars(
        select(JobRecord).where(JobRecord.status.in_(IN_FLIGHT_STATUSES))
    ).all()
    if not rows:
        return 0
    message = (
        "服务重启时任务尚未完成，后台处理已中断，无法自动恢复；"
        "请重新上传音频 / 视频并生成（本次未产生示例数据）。"
    )
    now = now_ms()
    for record in rows:
        record.status = STATUS_FAILED
        record.error_code = reason
        record.error_message = message
        record.progress = None
        record.stage_percent = None
        record.updated_at = now
    session.commit()
    return len(rows)


def inflight_object_keys(session: Session) -> list[tuple[str, str]]:
    """重启恢复前取出待清理的 OSS key，避免临时音频永久残留。"""
    rows = session.scalars(
        select(JobRecord).where(
            JobRecord.status.in_(IN_FLIGHT_STATUSES),
            JobRecord.oss_object_key != "",
        )
    ).all()
    return [(record.job_id, record.oss_object_key) for record in rows if record.oss_object_key]


__all__ = [
    "IN_FLIGHT_STATUSES",
    "STATUS_COMPLETED",
    "STATUS_EXTRACTING",
    "STATUS_EXTRACTING_AUDIO",
    "STATUS_FAILED",
    "STATUS_GENERATING_NOTE",
    "STATUS_SUBMITTING",
    "STATUS_TRANSCRIBING",
    "STATUS_UPLOADED",
    "STATUS_UPLOADING",
    "TERMINAL_STATUSES",
    "create_job",
    "fail_job",
    "get_job",
    "inflight_object_keys",
    "job_view",
    "load_transcript",
    "now_ms",
    "recover_inflight_jobs",
    "save_transcript",
    "update_job",
]