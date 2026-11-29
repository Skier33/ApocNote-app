"""数据库连接与会话管理（SQLite + SQLAlchemy 2.x）。

业务代码只通过 deps.get_db() 拿到 Session；本模块不知道「笔记内容」是什么，
也不包含任何业务规则，方便第三阶段整体换成 MySQL / Postgres。
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import Engine, create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from .models.db import Base, JobRecord, NoteRecord


def ensure_sqlite_dir(database_url: str) -> None:
    """sqlite URL 里的目录不存在就先建，避免启动即失败。

    绝对路径写法是 sqlite:////tmp/x.db（四个斜杠），手工切字符串会把
    「:」当成目录名，所以统一交给 SQLAlchemy 解析。
    """
    if not database_url.startswith("sqlite"):
        return
    raw = make_url(database_url).database
    if not raw or raw == ":memory:":
        return
    Path(raw).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)


class Database:
    """一个实例 = 一个库文件 + 一个 sessionmaker。"""

    def __init__(self, url: str) -> None:
        self.url = url
        ensure_sqlite_dir(url)
        kwargs: dict[str, object] = {"future": True}
        if url.startswith("sqlite"):
            # SQLite 默认禁止跨线程复用连接，FastAPI 同步视图跑在线程池里
            kwargs["connect_args"] = {"check_same_thread": False}
        self.engine: Engine = create_engine(url, **kwargs)
        self.session_factory: sessionmaker[Session] = sessionmaker(
            bind=self.engine, expire_on_commit=False, future=True
        )

    def create_all(self) -> None:
        Base.metadata.create_all(self.engine)

    def is_ready(self) -> bool:
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception:  # pragma: no cover - 库文件损坏 / 权限异常
            return False

    def count_notes(self) -> int:
        with self.session_factory() as session:
            return int(session.scalar(select(func.count()).select_from(NoteRecord)) or 0)

    def count_jobs(self) -> int:
        with self.session_factory() as session:
            return int(session.scalar(select(func.count()).select_from(JobRecord)) or 0)

    def dispose(self) -> None:
        self.engine.dispose()


def session_scope(db: Database) -> Iterator[Session]:
    """FastAPI 依赖形态的会话提供者（main.py 里绑定具体 Database 实例）。"""
    session = db.session_factory()
    try:
        yield session
    finally:
        session.close()
