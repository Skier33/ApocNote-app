"""最终安全验收：未处理异常与后台任务错误不得回传内部细节。"""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from app.main import create_app
from app.routers import notes as notes_router
from app.tests.conftest import GENERATE_BODY
from app.tests.test_phase4_asr import FakeAsr, FakeOss, make_asr_client, post_audio


def test_health_does_not_expose_database_path(client) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    database = response.json()["database"]
    assert "path" not in database
    assert ".db" not in str(database)


def test_unexpected_error_response_is_sanitized(settings_factory, stub) -> None:
    app = create_app(settings_factory(), transport=stub.transport)

    @app.get("/api/v1/__boom")
    def boom() -> None:
        raise RuntimeError("读取失败 /tmp/apocnote-video/private-test.mp4 sk-live-secret")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/v1/__boom")

    assert response.status_code == 500
    message = response.json()["error"]["message"]
    assert message == "服务内部错误，请稍后重试。"
    assert "/tmp" not in message and "private-test" not in message
    assert "RuntimeError" not in message and "sk-live" not in message


def test_asr_pipeline_generic_error_is_sanitized(settings_factory, stub) -> None:
    class BoomAsr(FakeAsr):
        async def fetch(self, task_id: str):
            raise RuntimeError("查询失败 /tmp/apocnote-video/private-test.mp4")

    client = make_asr_client(settings_factory, stub, FakeOss(), BoomAsr())
    try:
        job_id = post_audio(client).json()["jobId"]
        job = client.get(f"/api/v1/jobs/{job_id}").json()
    finally:
        client.__exit__(None, None, None)

    assert job["status"] == "failed"
    assert job["errorCode"] == "asr_internal_error"
    message = job["errorMessage"]
    assert "服务内部错误" in message
    assert "/tmp" not in message and "private-test" not in message
    assert "RuntimeError" not in message


def test_note_generic_error_is_sanitized(settings_factory, stub, monkeypatch) -> None:
    async def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("生成失败 /tmp/apocnote-video/private-test.mp4 sk-live-secret")

    captured: dict[str, str] = {}

    def capture_fail(job_id: str, message: str) -> None:
        captured["message"] = message

    monkeypatch.setattr(notes_router.note_service, "generate_note", boom)
    monkeypatch.setattr(notes_router.job_store, "fail", capture_fail)

    app = create_app(settings_factory(), transport=stub.transport)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)

    assert response.status_code == 500
    body_message = response.json()["error"]["message"]
    assert body_message == "服务内部错误，请稍后重试。"
    stored = captured.get("message", "")
    assert "服务内部错误" in stored
    assert "/tmp" not in stored and "private-test" not in stored
    assert "RuntimeError" not in stored and "sk-live" not in stored
