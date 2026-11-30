"""笔记业务编排：调用大模型 → Pydantic 校验 → 质量兜底 → 写入 SQLite。

数据库读写集中在本文件的几个函数里（save / load / patch），
router 只做 HTTP 语义，quality 只做内容规则，ai 客户端（Qwen / DeepSeek）只管上游调用。
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import date
from typing import Any, Optional

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.db import NoteRecord
from ..models.schemas import (
    ClassNote,
    GenerateNoteRequest,
    NoteDraft,
    NotePatchRequest,
)
from ..prompts.note_prompt import build_messages, repair_messages, source_length
from .ai_client import AIClient
from .contract import drop_optional_nulls
from .errors import (
    APIError,
    InvalidNotePayloadError,
    ModelOutputInvalidError,
    NoteNotFoundError,
    NoteQualityError,
)
from .job_store import job_store
from .quality import check_density, hydrate_ids, new_id, section_coverage

logger = logging.getLogger("apocnote.note")


# ------------------------------------------------------------------ 序列化


def note_to_payload(note: ClassNote) -> dict[str, Any]:
    """转成前端 ClassNote：外层 camelCase，ClassQuestion 保持 snake_case。

    入库 JSON 与 HTTP 响应体用同一个函数，保证「读回来的」和「存下来的」完全一致，
    并且按 services/contract.py 的名单处理可选字段（可选字段缺省、answer/solution 保留 null）。
    """
    return drop_optional_nulls(note.model_dump(mode="json", by_alias=True))


def payload_to_note(payload: dict[str, Any]) -> ClassNote:
    return ClassNote.model_validate(payload)


# ------------------------------------------------------------------ 组装


def stable_course_id(course_name: str) -> str:
    """前端没传 courseId 时，用课程名生成稳定 id。

    随机 id 会让同一节课的多次生成在「我的课程」里散成好几个「自建课程」，
    因为 CoursesPage / NotesPage 都是按 courseId 聚合的。
    """
    digest = hashlib.sha1(course_name.strip().encode("utf-8")).hexdigest()[:12]
    return f"course-{digest}"


def assemble_note(draft: NoteDraft, req: GenerateNoteRequest, note_id: Optional[str] = None) -> ClassNote:
    """把模型输出补齐成完整 ClassNote：id、课程信息、时间戳都由后端决定。"""
    now_ms = int(time.time() * 1000)
    title = draft.title.strip() or (req.chapter_label or "").strip() or "未命名课堂笔记"
    chapter_label = (req.chapter_label or "").strip() or title
    duration = req.file.duration if req.file and req.file.duration else req.transcript.duration
    return ClassNote(
        id=note_id or new_id("note"),
        title=title,
        course_id=(req.course_id or "").strip() or stable_course_id(req.course_name),
        course_name=req.course_name.strip(),
        chapter_label=chapter_label,
        lesson_date=date.today().isoformat(),
        style=req.style,
        mode=req.mode,
        summary=draft.summary,
        keywords=draft.keywords,
        teacher=draft.teacher.strip(),
        audio_duration=duration,
        chapters=draft.chapters,
        key_takeaways=draft.key_takeaways,
        homework=draft.homework or None,
        # 第二阶段：抽取链未落地，恒为空数组，绝不从笔记摘要反推题目
        class_questions=[],
        transcript=req.transcript.segments or None,
        created_at=now_ms,
        updated_at=now_ms,
        source=req.file,
    )


def format_validation_error(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors()[:12]:
        loc = ".".join(str(p) for p in err.get("loc", ()))
        parts.append(f"{loc}: {err.get('msg')}")
    return "; ".join(parts) or str(exc)


# ------------------------------------------------------------------ 生成


async def generate_note(
    session: Session,
    req: GenerateNoteRequest,
    client: AIClient,
    job_id: Optional[str] = None,
) -> ClassNote:
    """真实调用当前 AI 提供商生成笔记并落库。任何一步失败都抛异常，绝不返回示例数据。"""
    settings = client.settings
    messages = build_messages(req, settings.max_transcript_chars)
    # 与提示词完全同源的转录字数：模型看到多少，密度下限就按多少要求
    source_chars = source_length(req, settings.max_transcript_chars)
    attempts = max(1, client.repair_retries + 1)
    last_problem = ""
    last_exc: Optional[Exception] = None

    for attempt in range(attempts):
        if job_id:
            job_store.update(
                job_id,
                stage_index=2,
                percent=30 + attempt * 10,
                log=f"调用 {client.display_name}（{client.model_name}）生成笔记（第 {attempt + 1} 次）",
            )
        current = messages if attempt == 0 else repair_messages(messages, last_problem)
        try:
            data = await client.complete_json(current)
            draft = NoteDraft.model_validate(data)
            chars = check_density(req.mode, draft.chapters, draft.summary, draft.key_takeaways, source_chars)
            note = hydrate_ids(assemble_note(draft, req))
            note = payload_to_note(note_to_payload(note))  # 契约总校验（含 id / 日期 / 枚举）
        except (ModelOutputInvalidError, NoteQualityError, ValidationError) as exc:
            # 只有「输出形状 / 质量不合格」才做纠错重试；
            # 鉴权失败、余额不足、限流、超时、网络错误不在此列，会直接上抛，绝不静默降级
            last_problem = exc.message if isinstance(exc, APIError) else format_validation_error(exc)
            last_exc = exc
            logger.warning("模型输出未通过校验（第 %s 次）：%s", attempt + 1, last_problem)
            continue

        save_note(session, note)
        coverage = section_coverage(note)
        logger.info("笔记已生成并存库 id=%s 字数≈%s 板块=%s", note.id, chars, coverage)
        if job_id:
            job_store.update(job_id, stage_index=3, percent=90, stage_percent=100, log=f"结构校验通过：{json.dumps(coverage, ensure_ascii=False)}")
        return note

    message = (
        f"{client.display_name}连续 {attempts} 次输出未通过结构 / 质量校验，已停止（不会改用示例数据）。"
        f"最后一处问题：{last_problem}"
    )
    if isinstance(last_exc, NoteQualityError):
        error_cls = NoteQualityError
    elif isinstance(last_exc, ModelOutputInvalidError):
        # 保留具体提供商的错误码（qwen_output_invalid / deepseek_output_invalid）
        error_cls = type(last_exc)
    else:
        # Pydantic 校验失败等：同样按当前提供商给错误码
        error_cls = client.output_invalid_error
    raise error_cls(message, details={"attempts": attempts})


# ------------------------------------------------------------------ 持久化


def save_note(session: Session, note: ClassNote) -> NoteRecord:
    """插入或整体覆盖一条笔记。"""
    payload = note_to_payload(note)
    record = session.get(NoteRecord, note.id)
    if record is None:
        record = NoteRecord(id=note.id)
        session.add(record)
    record.course_id = note.course_id
    record.course_name = note.course_name
    record.title = note.title
    record.style = note.style
    record.mode = note.mode
    record.lesson_date = note.lesson_date
    record.note_json = json.dumps(payload, ensure_ascii=False)
    record.created_at = note.created_at
    record.updated_at = note.updated_at
    session.commit()
    return record


def load_record(session: Session, note_id: str) -> NoteRecord:
    record = session.get(NoteRecord, note_id)
    if record is None:
        raise NoteNotFoundError(f"没有找到笔记 {note_id}（服务重启后仍可从 SQLite 读取，请确认 id）")
    return record


def load_note(session: Session, note_id: str) -> ClassNote:
    record = load_record(session, note_id)
    try:
        return payload_to_note(json.loads(record.note_json))
    except (ValueError, ValidationError) as exc:
        raise InvalidNotePayloadError(f"笔记 {note_id} 的存储内容已损坏，无法解析：{exc}") from exc


def patch_note(session: Session, note_id: str, patch: NotePatchRequest) -> ClassNote:
    """保存用户对笔记的编辑，只覆盖显式提交的字段，并刷新 updatedAt。"""
    note = load_note(session, note_id)
    for field in ("title", "chapter_label", "style", "mode", "summary", "keywords", "teacher", "key_takeaways", "homework"):
        if field in patch.model_fields_set:
            setattr(note, field, getattr(patch, field))
    if "chapters" in patch.model_fields_set and patch.chapters is not None:
        # 章节已在 NotePatchRequest 里逐块校验过，这里只补 id / 公式引用
        note.chapters = [chapter.model_copy(deep=True) for chapter in patch.chapters]
        hydrate_ids(note)
    if "class_questions" in patch.model_fields_set and patch.class_questions is not None:
        # 课堂题目只来自前端对真实转录的规则识别；空数组合法，表示本节没有题目
        note.class_questions = [question.model_copy(deep=True) for question in patch.class_questions]
    note.updated_at = int(time.time() * 1000)
    try:
        # 整体契约再校验一次，防止编辑后的笔记不满足前端 ClassNote 类型
        validated = payload_to_note(note_to_payload(note))
    except ValidationError as exc:
        raise InvalidNotePayloadError(f"编辑后的笔记不符合数据契约：{format_validation_error(exc)}") from exc
    save_note(session, validated)
    return validated


def list_notes(session: Session, limit: int = 50) -> list[dict[str, Any]]:
    """轻量列表（联调用，返回摘要字段，不含正文）。"""
    rows = session.scalars(select(NoteRecord).order_by(NoteRecord.updated_at.desc()).limit(limit)).all()
    return [
        {
            "id": r.id,
            "title": r.title,
            "courseId": r.course_id,
            "courseName": r.course_name,
            "style": r.style,
            "mode": r.mode,
            "createdAt": r.created_at,
            "updatedAt": r.updated_at,
        }
        for r in rows
    ]


def note_exists(session: Session, note_id: str) -> bool:
    return session.get(NoteRecord, note_id) is not None


__all__ = [
    "assemble_note",
    "generate_note",
    "load_note",
    "note_exists",
    "note_to_payload",
    "patch_note",
    "payload_to_note",
    "save_note",
    "stable_course_id",
]
