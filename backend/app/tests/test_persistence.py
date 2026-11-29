"""SQLite 持久化：重启后仍可读、按 id 取、找不到时报错清晰。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.tests.conftest import GENERATE_BODY  # noqa: PLC0415


def _generate(client: TestClient) -> dict[str, Any]:
    response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
    assert response.status_code == 200, response.text
    return response.json()


def test_db_file_written(client: TestClient, generated_note: dict[str, Any]) -> None:
    db_path = Path(client.app.state.db.url.replace("sqlite:///", ""))
    assert db_path.exists()
    rows = sqlite3.connect(db_path).execute("SELECT id, course_name FROM notes").fetchall()
    assert rows == [(generated_note["id"], generated_note["courseName"])]
    raw = sqlite3.connect(db_path).execute("SELECT note_json FROM notes WHERE id = ?", (generated_note["id"],)).fetchone()[0]
    assert json.loads(raw)["title"] == generated_note["title"]


def test_note_survives_restart(make_client, tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'shared.db'}"
    first = make_client(database_url=url)
    note = _generate(first)
    first.__exit__(None, None, None)  # 进程结束

    second = make_client(database_url=url)  # 全新 app + 全新连接
    fetched = second.get(f"/api/v1/notes/{note['id']}")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json() == note
    second.__exit__(None, None, None)


def test_unknown_note_returns_clear_404(client: TestClient) -> None:
    response = client.get("/api/v1/notes/note_deadbeef")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "note_not_found"
    assert "note_deadbeef" in body["error"]["message"]


def test_generate_twice_creates_two_rows(client: TestClient) -> None:
    a = _generate(client)
    b = _generate(client)
    assert a["id"] != b["id"]
    assert len(client.get("/api/v1/notes").json()) == 2
