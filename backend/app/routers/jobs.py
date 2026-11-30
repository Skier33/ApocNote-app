"""任务状态接口。

GET /jobs/{job_id}            先查 SQLite 持久化任务，再回退第二阶段内存任务
GET /jobs/{job_id}/transcript 仅在 Paraformer 真正成功并已入库后返回转写结果

第四阶段重启后仍可查询任务；未完成的进程内任务在启动时被标记为 failed。
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ..models.schemas import JobView
from ..services import job_repository
from ..services.contract import drop_optional_nulls
from ..services.errors import JobNotFoundError, TranscriptNotReadyError
from ..services.job_store import job_store

router = APIRouter(tags=["jobs"])


def _json(model: JobView | object) -> JSONResponse:
    """与笔记接口同一套 null 策略：可选字段缺省，不输出 null。"""
    payload = model.model_dump(mode="json", by_alias=True)  # type: ignore[attr-defined]
    return JSONResponse(content=drop_optional_nulls(payload))


@router.get("/jobs/{job_id}", response_model=JobView, summary="查询任务状态")
def get_job(job_id: str, request: Request) -> JSONResponse:
    with request.app.state.db.session_factory() as session:
        record = job_repository.get_job(session, job_id)
        if record is not None:
            return _json(job_repository.job_view(record))
    view = job_store.view(job_id)
    if view is None:
        raise JobNotFoundError(
            f"没有任务 {job_id}。持久化任务只保留最近的处理记录；"
            "音频任务号来自 POST /asr，笔记生成任务号来自响应头 X-ApocNote-Job-Id。"
        )
    return _json(view)


@router.get("/jobs/{job_id}/transcript", summary="读取 ASR 转写结果（仅成功任务）")
def get_transcript(job_id: str, request: Request) -> JSONResponse:
    with request.app.state.db.session_factory() as session:
        record = job_repository.get_job(session, job_id)
    if record is None:
        raise JobNotFoundError(f"没有任务 {job_id}，无法读取转写结果。")
    if record.status == job_repository.STATUS_FAILED:
        raise TranscriptNotReadyError(
            f"任务 {job_id} 已失败（{record.error_code or 'unknown'}）："
            f"{record.error_message or '没有可用的转写结果'}。"
        )
    transcript = job_repository.load_transcript(record)
    if transcript is None:
        raise TranscriptNotReadyError(
            f"任务 {job_id} 的转写结果尚未生成（当前状态 {record.status}），请继续轮询 GET /jobs/{job_id}。"
        )
    return JSONResponse(content=transcript.model_dump(mode="json", by_alias=True))

# vvvvoyager and Skier
