"""GET /api/v1/health 与根路径。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_reports_db_and_qwen(client: TestClient) -> None:
    body = client.get("/api/v1/health").json()
    assert body["status"] == "ok"
    assert body["database"]["ready"] is True
    assert body["database"]["dialect"] == "sqlite"
    assert body["qwen"]["configured"] is True
    assert body["qwen"]["model"] == "qwen-plus"
    assert body["qwen"]["keySource"] == "environment"
    # 当前生效提供商（默认 qwen）
    assert body["ai"]["provider"] == "qwen"
    assert body["ai"]["configured"] is True
    assert body["ai"]["model"] == "qwen-plus"
    assert body["ai"]["keySource"] == "environment"


def test_health_never_leaks_api_key(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert "sk-test-fake-key-for-unit-tests" not in response.text
    assert "sk-test" not in response.text


def test_health_degraded_when_qwen_missing(make_client) -> None:
    app_client = make_client(dashscope_api_key="")
    body = app_client.get("/api/v1/health").json()
    assert body["status"] == "degraded"
    assert body["qwen"]["configured"] is False
    assert body["qwen"]["keySource"] == "missing"
    assert body["qwen"]["keyFingerprint"] is None
    app_client.__exit__(None, None, None)


def test_root_lists_endpoints(client: TestClient) -> None:
    body = client.get("/").json()
    assert "/api/v1/notes/generate" in body["endpoints"]
    assert body["qwenConfigured"] is True
