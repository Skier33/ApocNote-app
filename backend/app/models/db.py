"""SQLAlchemy ORM：只负责「笔记存在哪张表、有哪些可查询列」。

笔记正文以完整 JSON（前端 ClassNote 契约）存于 note_json 列，
业务层负责序列化 / 反序列化，本模块不做任何内容解析。
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import Index, Integer, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class NoteRecord(Base):
    __tablename__ = "notes"

    # 与 ClassNote.id 一致（note_xxxxxxxx）
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    course_id: Mapped[str] = mapped_column(Text, default="")
    course_name: Mapped[str] = mapped_column(Text, default="")
    title: Mapped[str] = mapped_column(Text, default="")
    style: Mapped[str] = mapped_column(Text, default="standard")
    mode: Mapped[str] = mapped_column(Text, default="detailed")
    lesson_date: Mapped[str] = mapped_column(Text, default="")
    # 前端 ClassNote 的原样 JSON（camelCase），保证读回来即可直接渲染
    note_json: Mapped[str] = mapped_column(Text, default="{}")
    # 毫秒时间戳，与 ClassNote.createdAt / updatedAt 保持同一单位
    created_at: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[int] = mapped_column(Integer, default=0)

    __table_args__ = (
        Index("ix_notes_course", "course_id", "course_name"),
        Index("ix_notes_updated", "updated_at"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 调试辅助
        return f"<NoteRecord id={self.id!r} course={self.course_name!r}>"


class JobRecord(Base):
    """一条课堂音频处理任务（上传 → OSS → Paraformer → 笔记 → 课堂题目）。

    与 notes 表相互独立；note_id 只记录最终关联的笔记，不建外键，
    这样笔记被单独删除时任务历史仍然可查。
    """

    __tablename__ = "jobs"

    job_id: Mapped[str] = mapped_column(Text, primary_key=True)
    kind: Mapped[str] = mapped_column(Text, default="asr_note")
    # uploaded / extracting_audio / uploading_to_oss / submitting_asr / transcribing /
    # generating_note / extracting_questions / completed / failed
    status: Mapped[str] = mapped_column(Text, default="uploaded")
    current_stage: Mapped[str] = mapped_column(Text, default="upload")
    # 后端无法从 Paraformer 获得精确百分比时保持 NULL，前端显示不确定进度，绝不编造数字
    progress: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    stage_percent: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    original_filename: Mapped[str] = mapped_column(Text, default="")
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    file_type: Mapped[str] = mapped_column(Text, default="")
    oss_object_key: Mapped[str] = mapped_column(Text, default="")
    asr_task_id: Mapped[str] = mapped_column(Text, default="")
    # TranscribeResult 的 JSON（camelCase）；ASR 成功前为空
    transcript: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    note_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[int] = mapped_column(Integer, default=0)

    __table_args__ = (
        Index("ix_jobs_status", "status"),
        Index("ix_jobs_created", "created_at"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 调试辅助
        return f"<JobRecord id={self.job_id!r} status={self.status!r}>"
