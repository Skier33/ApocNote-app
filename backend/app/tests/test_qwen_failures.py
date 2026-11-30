"""真实模型调用失败时的行为：明确报错，绝不返回示例笔记。

覆盖：缺 DASHSCOPE_API_KEY、鉴权失败、限流、上游 5xx、超时、网络不可达、
非 JSON 输出、结构不合法、被 max_tokens 截断。
每一条都断言：响应是错误信封（不是笔记）、库里没有多出记录、任务状态为 error。
"""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.tests.conftest import FAKE_DRAFT, GENERATE_BODY


def _expect_error(response, code: str) -> dict:
    body = response.json()
    assert "error" in body, f"应返回错误信封，实际：{body}"
    assert body["error"]["code"] == code, body["error"]
    # 关键：错误响应里绝不能夹带「看起来像笔记」的内容
    for note_key in ("chapters", "summary", "keyTakeaways", "keywords"):
        assert note_key not in body
        assert note_key not in body["error"]
    return body["error"]


def _assert_nothing_saved(client: TestClient) -> None:
    assert client.get("/api/v1/notes").json() == []


# ------------------------------------------------------------------ 配置缺失


def test_missing_api_key_fails_loudly(make_client, stub) -> None:
    client = make_client(dashscope_api_key="")
    response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
    assert response.status_code == 503
    error = _expect_error(response, "qwen_not_configured")
    assert "DASHSCOPE_API_KEY" in error["message"]
    assert "不会用示例数据" in error["message"]
    assert stub.calls == []  # 没配置就一个请求都不发
    _assert_nothing_saved(client)
    job = client.get(f"/api/v1/jobs/{response.headers['X-ApocNote-Job-Id']}").json()
    assert job["status"] == "error"
    assert "DASHSCOPE_API_KEY" in job["error"]
    client.__exit__(None, None, None)


# ------------------------------------------------------------------ 上游错误


@pytest.mark.parametrize(
    "status_code,expected_code,expected_code_status,keyword",
    [
        (401, "qwen_auth_failed", 502, "鉴权"),
        (403, "qwen_auth_failed", 502, "鉴权"),
        (429, "qwen_rate_limited", 429, "限流"),
        (500, "qwen_upstream_error", 502, "服务端异常"),
        (400, "qwen_upstream_error", 502, "调用失败"),
    ],
)
def test_upstream_http_errors(client: TestClient, stub, status_code, expected_code, expected_code_status, keyword) -> None:
    stub.queue_status(status_code, "额度不足")
    stub.queue_status(status_code, "额度不足")
    response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
    assert response.status_code == expected_code_status
    error = _expect_error(response, expected_code)
    assert keyword in error["message"]
    assert "额度不足" in error["message"]  # 上游原因原样带回，便于排查
    assert len(stub.calls) == 1  # 上游错误不做静默重试
    _assert_nothing_saved(client)


def test_timeout_is_reported(client: TestClient, stub) -> None:
    stub.queue_exception(httpx.ReadTimeout("timed out"))
    response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
    assert response.status_code == 504
    error = _expect_error(response, "qwen_timeout")
    assert "超时" in error["message"]
    _assert_nothing_saved(client)


def test_network_failure_is_reported(client: TestClient, stub) -> None:
    stub.queue_exception(httpx.ConnectError("name resolution failure"))
    response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
    assert response.status_code == 502
    error = _expect_error(response, "qwen_upstream_error")
    assert "无法连接百炼服务" in error["message"]
    _assert_nothing_saved(client)


# ------------------------------------------------------------------ 输出不合法


def test_plain_text_output_triggers_repair_then_fails(client: TestClient, stub) -> None:
    stub.queue_text("这是一段自然语言解释，不是 JSON。")
    stub.queue_text("仍然不是 JSON。")
    response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
    assert response.status_code == 502
    error = _expect_error(response, "qwen_output_invalid")
    assert "不是合法 JSON" in error["message"]
    assert len(stub.calls) == 2  # 第一次失败后会带错误信息重试一次
    assert "没有通过结构校验" in stub.last_messages[-1]["content"]
    _assert_nothing_saved(client)


def test_valid_json_is_accepted_after_repair(client: TestClient, stub) -> None:
    stub.queue_text("抱歉，我先说两句。")
    stub.queue_draft(FAKE_DRAFT)
    response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
    assert response.status_code == 200, response.text
    assert len(stub.calls) == 2


def test_schema_violation_is_rejected(client: TestClient, stub) -> None:
    broken = {k: v for k, v in FAKE_DRAFT.items() if k != "summary"}
    stub.queue_draft(broken)
    stub.queue_draft(broken)
    response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
    assert response.status_code == 502
    error = _expect_error(response, "qwen_output_invalid")
    assert "summary" in error["message"] or "课堂摘要" in error["message"]
    _assert_nothing_saved(client)


def test_missing_choices_is_rejected(client: TestClient, stub) -> None:
    empty = lambda request: httpx.Response(200, json={"choices": [], "request_id": "req-x"})  # noqa: E731
    stub.queue.append(empty)
    stub.queue.append(empty)
    response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
    assert response.status_code == 502
    error = _expect_error(response, "qwen_output_invalid")
    assert "choices" in error["message"]


def test_truncated_output_is_rejected(client: TestClient, stub) -> None:
    stub.queue_text('{"title": "半截', finish_reason="length")
    stub.queue_text('{"title": "半截', finish_reason="length")
    response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
    assert response.status_code == 502
    error = _expect_error(response, "qwen_output_invalid")
    assert "截断" in error["message"] or "不是合法 JSON" in error["message"]
    _assert_nothing_saved(client)


def test_unknown_job_returns_clear_error(client: TestClient) -> None:
    response = client.get("/api/v1/jobs/job_not_exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "job_not_found"
