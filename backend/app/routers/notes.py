"""笔记接口。

    POST  /api/v1/notes/generate       真实调用当前 AI 提供商生成结构化笔记（本阶段同步）
    GET   /api/v1/notes/{note_id}      读取 SQLite 中的笔记
    PATCH /api/v1/notes/{note_id}      保存用户编辑
    GET   /api/v1/notes                联调辅助：最近笔记摘要

响应体就是前端 src/types/index.ts 里的 ClassNote（camelCase），
生成成功时通过响应头 X-ApocNote-Job-Id 返回任务号，供 GET /jobs/{job_id} 查询。
"""

from __future__ import annotations

import logging
import time

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..deps import get_ai, get_db
from ..models.schemas import ClassNote, GenerateNoteRequest, NotePatchRequest
from ..services import job_repository, note_service
from ..services.ai_client import AIClient
from ..services.errors import APIError, JobNotFoundError, JobStateError
from ..services.job_store import job_store
from ..services.quality import new_id

logger = logging.getLogger("apocnote.notes")

router = APIRouter(tags=["notes"])


def note_response(note: ClassNote, headers: dict[str, str] | None = None) -> JSONResponse:
    """按前端契约出响应体：与入库 JSON 完全同一份 payload。

    这里不能交给 FastAPI 的 response_model 直接序列化 —— Pydantic 会把 TS 里
    `field?: T` 的可选字段补成 null（tsc 结构探针报 12 处类型不兼容），
    所以显式返回处理好的 JSON。response_model 仍保留，用于 /docs 的 schema。
    """
    return JSONResponse(content=note_service.note_to_payload(note), headers=headers)


@router.post(
    "/notes/generate",
    response_model=ClassNote,
    summary="由课堂转录文本生成结构化笔记（Qwen / DeepSeek，由 AI_PROVIDER 决定）",
)
async def generate_note(
    payload: GenerateNoteRequest,
    session: Session = Depends(get_db),
    client: AIClient = Depends(get_ai),
) -> ClassNote:
    db_job = None
    if payload.job_id:
        db_job = job_repository.get_job(session, payload.job_id)
        if db_job is None:
            raise JobNotFoundError(
                f"没有音频任务 {payload.job_id}，无法把笔记生成并入该任务链。"
                "请先用 POST /asr 上传音频。"
            )
        if db_job.status == job_repository.STATUS_FAILED:
            raise JobStateError(
                f"音频任务 {payload.job_id} 已失败（{db_job.error_code or 'unknown'}）："
                f"{db_job.error_message or '无法继续生成笔记'}。"
            )
        if not db_job.transcript:
            raise JobStateError(
                f"音频任务 {payload.job_id} 的转写尚未完成（当前 {db_job.status}），"
                f"请先轮询 GET /jobs/{payload.job_id} 并取得转写结果。"
            )
        # 幂等：同一任务已经生成过笔记时直接复用，避免刷新 / 重试把同一段音频生成两遍
        if db_job.note_id and db_job.status in (
            job_repository.STATUS_EXTRACTING,
            job_repository.STATUS_COMPLETED,
        ):
            try:
                existing = note_service.load_note(session, db_job.note_id)
            except APIError:
                existing = None
            if existing is not None:
                logger.info(
                    "任务已有笔记，复用而不重复生成 job=%s note=%s",
                    payload.job_id,
                    existing.id,
                )
                return note_response(existing, {"X-ApocNote-Job-Id": payload.job_id})
        job_repository.update_job(
            session,
            payload.job_id,
            status=job_repository.STATUS_GENERATING_NOTE,
            current_stage="note",
            progress=None,
            stage_percent=None,
            error_code=None,
            error_message=None,
        )
        job_id = payload.job_id
        logger.info("ASR 任务进入笔记生成 job=%s", job_id)
    else:
        job_id = new_id("job")
        job_store.create(job_id)
        job_store.update(
            job_id,
            log=f"收到生成请求：{payload.course_name} / style={payload.style} / mode={payload.mode}",
        )

    started = time.perf_counter()
    try:
        note = await note_service.generate_note(session, payload, client, job_id)
    except APIError as exc:
        if db_job is not None:
            job_repository.fail_job(
                session, job_id, code=exc.code, message=exc.message, stage="note"
            )
        else:
            job_store.fail(job_id, exc.message)
        exc.headers = {**exc.headers, "X-ApocNote-Job-Id": job_id}
        logger.warning("生成失败 job=%s code=%s：%s", job_id, exc.code, exc.message)
        raise
    except Exception as exc:  # 兜底：任何意外都不允许留下「假成功」
        # 异常原文可能包含服务器路径 / 上游响应；只写服务端日志，任务存固定提示。
        logger.exception("笔记生成未处理异常 job=%s", job_id)
        message = "笔记生成失败：服务内部错误，请稍后重试。"
        if db_job is not None:
            job_repository.fail_job(
                session,
                job_id,
                code="note_generation_failed",
                message=message,
                stage="note",
            )
        else:
            job_store.fail(job_id, message)
        raise
    logger.info(
        "生成成功 job=%s note=%s 用时 %.1fs", job_id, note.id, time.perf_counter() - started
    )
    if db_job is not None:
        # 笔记已落库；下一阶段是前端用真实转录识别课堂题目，随后 PATCH 回存
        job_repository.update_job(
            session,
            job_id,
            status=job_repository.STATUS_EXTRACTING,
            current_stage="questions",
            note_id=note.id,
            progress=None,
            stage_percent=None,
        )
    else:
        job_store.succeed(job_id, note.id)
    return note_response(note, {"X-ApocNote-Job-Id": job_id})


@router.get("/notes/{note_id}", response_model=ClassNote, summary="读取笔记")
def read_note(note_id: str, session: Session = Depends(get_db)) -> JSONResponse:
    return note_response(note_service.load_note(session, note_id))


@router.patch("/notes/{note_id}", response_model=ClassNote, summary="保存用户对笔记的编辑")
def edit_note(
    note_id: str,
    payload: NotePatchRequest,
    session: Session = Depends(get_db),
) -> JSONResponse:
    note = note_service.patch_note(session, note_id, payload)
    if payload.job_id:
        record = job_repository.get_job(session, payload.job_id)
        if record is None:
            logger.warning("PATCH 携带的音频任务不存在 job=%s，笔记已保存", payload.job_id)
        elif record.status != job_repository.STATUS_FAILED:
            # 课堂题目（可能为空数组）随笔记一起回存，整条音频任务链到此完成
            job_repository.update_job(
                session,
                payload.job_id,
                status=job_repository.STATUS_COMPLETED,
                current_stage="done",
                progress=100,
                stage_percent=100,
                note_id=note.id,
                error_code=None,
                error_message=None,
            )
            logger.info("音频任务完成 job=%s note=%s", payload.job_id, note.id)
    return note_response(note)


@router.get("/notes", summary="最近笔记列表（联调辅助，不含正文）")
def recent_notes(
    session: Session = Depends(get_db),
    limit: int = Query(default=20, ge=1, le=200),
) -> list[dict[str, object]]:
    return note_service.list_notes(session, limit)
