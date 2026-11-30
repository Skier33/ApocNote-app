"""DeepSeek 接入（AI_PROVIDER=deepseek）。

覆盖：
1. 环境变量 / .env 读取与官方默认值（deepseek-flash、api.deepseek.com、thinking=disabled）；
2. AI_PROVIDER 在 qwen / deepseek 之间切换，且两个提供商的密钥互不串用；
3. 官方 OpenAI 兼容请求形状（URL、Bearer、model、response_format、thinking、stream）；
4. 未配置密钥：503 deepseek_not_configured、零请求、零写入、任务状态 error；
5. 鉴权失败 / 402 余额不足 / 429 限流 / 5xx / 400 模型名：错误码与状态码明确；
6. 超时 / 网络错误 / 代理错误；
7. 非 JSON、空白内容（JSON 模式替换）、截断、content_filter、缺 choices、schema 违规；
8. 成功路径：Pydantic 校验 → 质量校验 → SQLite 存读一致 → PATCH 编辑；
9. health / 根路径报告当前提供商且不泄露密钥。

这些用例全部由 httpx.MockTransport（conftest.QwenStub）应答，不会发出真实网络请求。
真实密钥验证请运行 scripts/live_check.py；没有真实 key 时它必须输出 SKIPPED。
"""

from __future__ import annotations

import asyncio
import hashlib
import sqlite3
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.services.ai_client import build_ai_client
from app.services.deepseek_service import DeepSeekClient
from app.services.errors import DeepSeekProxyError
from app.services.qwen_service import QwenClient
from app.tests.conftest import FAKE_DRAFT, GENERATE_BODY

DEEPSEEK_KEY = "sk-DeepSeekFakeKeyForTests-abcdef123456"
QWEN_KEY = "sk-QwenFakeKeyForTests-zzzzzz999999"

DEEPSEEK_ENV_NAMES = (
    "AI_PROVIDER",
    "DEEPSEEK_API_KEY",
    "DEEPSEEK_BASE_URL",
    "DEEPSEEK_MODEL",
    "DEEPSEEK_TIMEOUT_SECONDS",
    "DEEPSEEK_TEMPERATURE",
    "DEEPSEEK_MAX_TOKENS",
    "DEEPSEEK_THINKING",
    "DEEPSEEK_REPAIR_RETRIES",
)


def point_env_file(monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
    """把 Settings 的 .env 指向临时文件，并清掉进程里的相关变量。"""
    monkeypatch.setitem(Settings.model_config, "env_file", path)
    for name in ("DASHSCOPE_API_KEY", "DASHSCOPE_BASE_URL", "QWEN_MODEL", *DEEPSEEK_ENV_NAMES):
        monkeypatch.delenv(name, raising=False)


def deepseek_client(make_client: Callable[..., TestClient], **overrides: Any) -> TestClient:
    base: dict[str, Any] = {
        "ai_provider": "deepseek",
        "deepseek_api_key": DEEPSEEK_KEY,
        "dashscope_api_key": QWEN_KEY,
    }
    base.update(overrides)
    return make_client(**base)


def expect_error(response: httpx.Response, code: str) -> dict[str, Any]:
    body = response.json()
    assert "error" in body, f"应返回错误信封，实际：{body}"
    assert body["error"]["code"] == code, body["error"]
    for note_key in ("chapters", "summary", "keyTakeaways", "keywords"):
        assert note_key not in body
        assert note_key not in body["error"]
    return body["error"]


def assert_nothing_saved(client: TestClient) -> None:
    assert client.get("/api/v1/notes").json() == []


# ------------------------------------------------------------------ 1. 配置读取


def test_deepseek_defaults_follow_official_docs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    point_env_file(monkeypatch, tmp_path / "missing.env")
    conf = Settings()

    # 默认仍是 qwen，保证第二阶段已部署环境不变
    assert conf.ai_provider == "qwen"
    assert conf.ai_key_env_name == "DASHSCOPE_API_KEY"

    # DeepSeek 默认值：与官方文档核对（2026-11）
    assert conf.deepseek_api_key == ""
    assert conf.deepseek_base_url == "https://api.deepseek.com"
    assert conf.deepseek_model == "deepseek-flash", "deepseek-chat / deepseek-reasoner 已下线"
    assert conf.deepseek_thinking == "disabled", "不显式关闭时官方默认开启思考模式"
    assert conf.deepseek_timeout_seconds == 120
    assert conf.deepseek_temperature == 0.3
    assert conf.deepseek_max_tokens == 8000
    assert conf.deepseek_repair_retries == 1
    assert conf.deepseek_configured is False
    assert conf.deepseek_chat_completions_url == "https://api.deepseek.com/chat/completions"
    assert conf.deepseek_key_fingerprint() is None


def test_deepseek_env_vars_are_read(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    point_env_file(monkeypatch, tmp_path / "missing.env")
    monkeypatch.setenv("AI_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", DEEPSEEK_KEY)
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://relay.example.com/v1/")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-v4-pro")
    monkeypatch.setenv("DEEPSEEK_TIMEOUT_SECONDS", "90")
    monkeypatch.setenv("DEEPSEEK_TEMPERATURE", "0.7")
    monkeypatch.setenv("DEEPSEEK_MAX_TOKENS", "16000")
    monkeypatch.setenv("DEEPSEEK_THINKING", "enabled")
    monkeypatch.setenv("DEEPSEEK_REPAIR_RETRIES", "2")
    conf = Settings()

    assert conf.ai_provider == "deepseek"
    assert conf.deepseek_api_key == DEEPSEEK_KEY
    assert conf.deepseek_base_url == "https://relay.example.com/v1", "末尾斜杠应被去掉"
    assert conf.deepseek_model == "deepseek-v4-pro"
    assert conf.deepseek_timeout_seconds == 90
    assert conf.deepseek_temperature == 0.7
    assert conf.deepseek_max_tokens == 16000
    assert conf.deepseek_thinking == "enabled"
    assert conf.deepseek_repair_retries == 2
    assert conf.deepseek_chat_completions_url == "https://relay.example.com/v1/chat/completions"
    assert conf.ai_configured is True
    assert conf.ai_model == "deepseek-v4-pro"
    assert conf.ai_base_url == "https://relay.example.com/v1"
    assert conf.ai_key_env_name == "DEEPSEEK_API_KEY"


def test_deepseek_values_can_come_from_dotenv(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "AI_PROVIDER=deepseek\n"
        f"DEEPSEEK_API_KEY={DEEPSEEK_KEY}\n"
        "DEEPSEEK_MODEL=deepseek-v4-pro\n",
        encoding="utf-8",
    )
    point_env_file(monkeypatch, dotenv)
    conf = Settings()
    assert conf.ai_provider == "deepseek"
    assert conf.deepseek_api_key == DEEPSEEK_KEY
    assert conf.deepseek_model == "deepseek-v4-pro"


def test_blank_deepseek_model_and_base_fall_back_to_defaults(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """`.env.example` 里 DEEPSEEK_MODEL= 留空时不能发出空模型名。"""
    point_env_file(monkeypatch, tmp_path / "missing.env")
    monkeypatch.setenv("DEEPSEEK_MODEL", "   ")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "")
    conf = Settings()
    assert conf.deepseek_model == "deepseek-flash"
    assert conf.deepseek_base_url == "https://api.deepseek.com"
    assert conf.deepseek_chat_completions_url == "https://api.deepseek.com/chat/completions"


def test_deepseek_key_fingerprint_is_irreversible(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    point_env_file(monkeypatch, tmp_path / "missing.env")
    conf = Settings(deepseek_api_key=DEEPSEEK_KEY)
    fingerprint = conf.deepseek_key_fingerprint()
    assert fingerprint == "sha256:" + hashlib.sha256(DEEPSEEK_KEY.encode()).hexdigest()[:12]
    assert DEEPSEEK_KEY not in fingerprint
    assert Settings(deepseek_api_key="").deepseek_key_fingerprint() is None


# ------------------------------------------------------------------ 2. 提供商切换


def test_build_ai_client_switches_between_providers(settings_factory) -> None:
    deepseek = build_ai_client(settings_factory(ai_provider="deepseek", deepseek_api_key=DEEPSEEK_KEY))
    assert isinstance(deepseek, DeepSeekClient)
    assert deepseek.provider == "deepseek"
    assert deepseek.display_name == "DeepSeek"
    assert deepseek.model_name == "deepseek-flash"
    assert deepseek.repair_retries == 1

    qwen = build_ai_client(settings_factory(ai_provider="qwen"))
    assert isinstance(qwen, QwenClient)
    assert qwen.provider == "qwen"
    assert qwen.model_name == "qwen-plus"


def test_deepseek_provider_does_not_reuse_the_qwen_key(make_client, stub) -> None:
    """DeepSeek 模式下即使有 DASHSCOPE_API_KEY，也必须用 DEEPSEEK_API_KEY。"""
    client = deepseek_client(make_client)
    try:
        stub.queue_draft(FAKE_DRAFT)
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 200, response.text
        request = stub.calls[0]
        assert request.headers["authorization"] == f"Bearer {DEEPSEEK_KEY}"
        assert request.headers["authorization"] != f"Bearer {QWEN_KEY}"
        assert request.url.host == "api.deepseek.com"
    finally:
        client.__exit__(None, None, None)


def test_qwen_provider_does_not_reuse_the_deepseek_key(make_client, stub) -> None:
    client = make_client(ai_provider="qwen", dashscope_api_key=QWEN_KEY, deepseek_api_key=DEEPSEEK_KEY)
    try:
        stub.queue_draft(FAKE_DRAFT)
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 200, response.text
        request = stub.calls[0]
        assert request.headers["authorization"] == f"Bearer {QWEN_KEY}"
        assert request.url.host == "dashscope.aliyuncs.com"
    finally:
        client.__exit__(None, None, None)


def test_switch_to_deepseek_without_its_key_fails_even_if_qwen_key_exists(make_client, stub) -> None:
    client = deepseek_client(make_client, deepseek_api_key="")
    try:
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 503
        error = expect_error(response, "deepseek_not_configured")
        assert "DEEPSEEK_API_KEY" in error["message"]
        assert stub.calls == [], "没配置就一个请求都不能发"
        assert_nothing_saved(client)
        job = client.get(f"/api/v1/jobs/{response.headers['X-ApocNote-Job-Id']}").json()
        assert job["status"] == "error"
        assert "DEEPSEEK_API_KEY" in job["error"]
    finally:
        client.__exit__(None, None, None)


def test_switching_back_to_qwen_without_qwen_key_does_not_use_deepseek_key(make_client, stub) -> None:
    client = make_client(ai_provider="qwen", dashscope_api_key="", deepseek_api_key=DEEPSEEK_KEY)
    try:
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 503
        error = expect_error(response, "qwen_not_configured")
        assert "DASHSCOPE_API_KEY" in error["message"]
        assert stub.calls == []
        assert_nothing_saved(client)
    finally:
        client.__exit__(None, None, None)


# ------------------------------------------------------------------ 3. 成功路径与请求形状


def test_deepseek_generate_success_request_shape_and_sqlite(make_client, stub) -> None:
    client = deepseek_client(make_client)
    try:
        stub.queue_draft(FAKE_DRAFT)
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 200, response.text
        note = response.json()
        assert note["title"] == FAKE_DRAFT["title"]
        assert note["classQuestions"] == []

        # ---- 官方 OpenAI 兼容请求形状
        assert len(stub.calls) == 1
        request = stub.calls[0]
        assert str(request.url) == "https://api.deepseek.com/chat/completions"
        assert request.headers["authorization"] == f"Bearer {DEEPSEEK_KEY}"
        payload = stub.bodies[0]
        assert payload["model"] == "deepseek-flash"
        assert payload["stream"] is False
        assert payload["response_format"] == {"type": "json_object"}
        assert payload["thinking"] == {"type": "disabled"}, "必须显式关闭思考模式"
        assert payload["temperature"] == 0.3
        assert payload["max_tokens"] == 8000

        # 提示词：课堂原文、风格、详略都进 user message；JSON 模式要求出现 json 字样
        assert payload["messages"][0]["role"] == "system"
        user_text = payload["messages"][1]["content"]
        assert "动量守恒定律" in user_text
        assert "style=standard" in user_text and "mode=detailed" in user_text
        assert "json" in "\n".join(m["content"] for m in payload["messages"]).lower()

        # ---- 响应与日志不泄露密钥
        assert DEEPSEEK_KEY not in response.text
        job = client.get(f"/api/v1/jobs/{response.headers['X-ApocNote-Job-Id']}").json()
        assert job["status"] == "success"
        assert any("DeepSeek" in line and "deepseek-flash" in line for line in job["logs"])

        # ---- SQLite：存下来的与读回来的完全一致
        fetched = client.get(f"/api/v1/notes/{note['id']}")
        assert fetched.status_code == 200
        assert fetched.json() == note
        db_path = Path(client.app.state.db.url.replace("sqlite:///", ""))
        rows = sqlite3.connect(db_path).execute("SELECT id FROM notes").fetchall()
        assert rows == [(note["id"],)]

        # ---- 编辑保存 / 阅读链路不受提供商切换影响
        patched = client.patch(
            f"/api/v1/notes/{note['id']}", json={"title": "动量守恒定律（课后修订）"}
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["title"] == "动量守恒定律（课后修订）"
        assert client.get(f"/api/v1/notes/{note['id']}").json()["title"] == "动量守恒定律（课后修订）"
        assert [row["id"] for row in client.get("/api/v1/notes").json()] == [note["id"]]
    finally:
        client.__exit__(None, None, None)


def test_deepseek_custom_model_and_base_url_are_used(make_client, stub) -> None:
    client = deepseek_client(
        make_client,
        deepseek_model="deepseek-v4-pro",
        deepseek_base_url="https://gateway.example.com/deepseek/v1/",
    )
    try:
        stub.queue_draft(FAKE_DRAFT)
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 200, response.text
        assert str(stub.calls[0].url) == "https://gateway.example.com/deepseek/v1/chat/completions"
        assert stub.bodies[0]["model"] == "deepseek-v4-pro"
    finally:
        client.__exit__(None, None, None)


# ------------------------------------------------------------------ 4. 上游 HTTP 错误


@pytest.mark.parametrize(
    "status_code,expected_code,expected_http,keyword",
    [
        (401, "deepseek_auth_failed", 502, "鉴权"),
        (403, "deepseek_auth_failed", 502, "鉴权"),
        (402, "deepseek_insufficient_balance", 402, "余额不足"),
        (429, "deepseek_rate_limited", 429, "限流"),
        (500, "deepseek_upstream_error", 502, "服务端异常"),
        (503, "deepseek_upstream_error", 502, "服务端异常"),
        (400, "deepseek_upstream_error", 502, "模型名"),
        (422, "deepseek_upstream_error", 502, "模型名"),
    ],
)
def test_deepseek_upstream_http_errors(
    make_client, stub, status_code, expected_code, expected_http, keyword
) -> None:
    client = deepseek_client(make_client)
    try:
        stub.queue_status(status_code, "上游原因：额度或参数异常")
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == expected_http
        error = expect_error(response, expected_code)
        assert keyword in error["message"]
        assert "上游原因" in error["message"], "上游信息要原样带回，便于排查"
        assert DEEPSEEK_KEY not in response.text
        assert len(stub.calls) == 1, "鉴权 / 余额 / 限流 / 5xx 不该静默重试"
        assert_nothing_saved(client)
    finally:
        client.__exit__(None, None, None)


def test_deepseek_rate_limit_passes_retry_after(make_client, stub) -> None:
    client = deepseek_client(make_client)
    try:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                429,
                json={"error": {"message": "slow down"}},
                headers={"Retry-After": "7"},
            )

        stub.queue.append(handler)
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 429
        assert response.headers["retry-after"] == "7"
        error = response.json()["error"]
        assert error["code"] == "deepseek_rate_limited"
        assert "7s" in error["message"]
        assert_nothing_saved(client)
    finally:
        client.__exit__(None, None, None)


# ------------------------------------------------------------------ 5. 网络层错误


def test_deepseek_timeout_is_reported(make_client, stub) -> None:
    client = deepseek_client(make_client)
    try:
        stub.queue_exception(httpx.ReadTimeout("timed out"))
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 504
        error = expect_error(response, "deepseek_timeout")
        assert "超时" in error["message"]
        assert "DEEPSEEK_TIMEOUT_SECONDS" in error["message"]
        assert_nothing_saved(client)
    finally:
        client.__exit__(None, None, None)


def test_deepseek_network_failure_is_reported(make_client, stub) -> None:
    client = deepseek_client(make_client)
    try:
        stub.queue_exception(httpx.ConnectError("name resolution failure"))
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 502
        error = expect_error(response, "deepseek_upstream_error")
        assert "无法连接 DeepSeek 服务" in error["message"]
        assert_nothing_saved(client)
    finally:
        client.__exit__(None, None, None)


def test_deepseek_midflight_proxy_error_is_not_auth(make_client, stub) -> None:
    client = deepseek_client(make_client)
    try:
        stub.queue_exception(httpx.ProxyError("tunnel failed"))
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 502
        error = expect_error(response, "deepseek_proxy_error")
        assert "代理" in error["message"]
        assert "与 DEEPSEEK_API_KEY 无关" in error["message"]
        assert DEEPSEEK_KEY not in response.text
        assert_nothing_saved(client)
    finally:
        client.__exit__(None, None, None)


def test_broken_proxy_url_raises_deepseek_proxy_error_before_request(
    monkeypatch: pytest.MonkeyPatch, settings_factory
) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:notaport")
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1,[::1]")
    conf = settings_factory(ai_provider="deepseek", deepseek_api_key=DEEPSEEK_KEY)
    client = DeepSeekClient(conf)

    async def scenario() -> None:
        try:
            with pytest.raises(DeepSeekProxyError) as info:
                await client.complete_json([{"role": "user", "content": "hi"}])
        finally:
            await client.aclose()
        message = str(info.value)
        assert "InvalidURL" in message
        assert "与 DEEPSEEK_API_KEY 无关" in message
        assert DEEPSEEK_KEY not in message

    asyncio.run(scenario())


# ------------------------------------------------------------------ 6. 输出不合法


def test_deepseek_plain_text_triggers_repair_then_fails(make_client, stub) -> None:
    client = deepseek_client(make_client)
    try:
        stub.queue_text("这是一段自然语言解释，不是 JSON。")
        stub.queue_text("仍然不是 JSON。")
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 502
        error = expect_error(response, "deepseek_output_invalid")
        assert "不是合法 JSON" in error["message"]
        assert len(stub.calls) == 2, "第一次失败后会带错误信息纠错重试一次"
        assert "没有通过结构校验" in stub.last_messages[-1]["content"]
        assert DEEPSEEK_KEY not in response.text
        assert_nothing_saved(client)
    finally:
        client.__exit__(None, None, None)


def test_deepseek_valid_json_is_accepted_after_repair(make_client, stub) -> None:
    client = deepseek_client(make_client)
    try:
        stub.queue_text("抱歉，我先说两句。")
        stub.queue_draft(FAKE_DRAFT)
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 200, response.text
        assert len(stub.calls) == 2
        assert len(client.get("/api/v1/notes").json()) == 1
    finally:
        client.__exit__(None, None, None)


def test_deepseek_blank_content_is_rejected(make_client, stub) -> None:
    """官方文档：JSON 模式下无法解析的输出会被替换成空格。"""
    client = deepseek_client(make_client)
    try:
        stub.queue_text("   ")
        stub.queue_text("   ")
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 502
        error = expect_error(response, "deepseek_output_invalid")
        assert "替换成空格" in error["message"]
        assert len(stub.calls) == 2
        assert_nothing_saved(client)
    finally:
        client.__exit__(None, None, None)


def test_deepseek_truncated_output_is_rejected(make_client, stub) -> None:
    client = deepseek_client(make_client)
    try:
        stub.queue_text('{"title": "半截', finish_reason="length")
        stub.queue_text('{"title": "半截', finish_reason="length")
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 502
        error = expect_error(response, "deepseek_output_invalid")
        assert "截断" in error["message"]
        assert_nothing_saved(client)
    finally:
        client.__exit__(None, None, None)


def test_deepseek_content_filter_is_rejected(make_client, stub) -> None:
    client = deepseek_client(make_client)
    try:
        stub.queue_text("", finish_reason="content_filter")
        stub.queue_text("", finish_reason="content_filter")
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 502
        error = expect_error(response, "deepseek_output_invalid")
        assert "内容安全" in error["message"]
        assert_nothing_saved(client)
    finally:
        client.__exit__(None, None, None)


def test_deepseek_missing_choices_is_rejected(make_client, stub) -> None:
    client = deepseek_client(make_client)
    try:
        empty = lambda request: httpx.Response(200, json={"id": "resp-x", "choices": []})  # noqa: E731
        stub.queue.append(empty)
        stub.queue.append(empty)
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 502
        error = expect_error(response, "deepseek_output_invalid")
        assert "choices" in error["message"]
        assert_nothing_saved(client)
    finally:
        client.__exit__(None, None, None)


def test_deepseek_schema_violation_is_rejected(make_client, stub) -> None:
    client = deepseek_client(make_client)
    try:
        broken = {key: value for key, value in FAKE_DRAFT.items() if key != "summary"}
        stub.queue_draft(broken)
        stub.queue_draft(broken)
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 502
        error = expect_error(response, "deepseek_output_invalid")
        assert "summary" in error["message"] or "课堂摘要" in error["message"]
        assert len(stub.calls) == 2
        assert_nothing_saved(client)
    finally:
        client.__exit__(None, None, None)


def test_deepseek_insufficient_system_resource_is_upstream_not_retried(make_client, stub) -> None:
    client = deepseek_client(make_client)
    try:
        stub.queue_text("", finish_reason="insufficient_system_resource")
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 502
        error = expect_error(response, "deepseek_upstream_error")
        assert "未能完成本次生成" in error["message"]
        assert len(stub.calls) == 1
        assert_nothing_saved(client)
    finally:
        client.__exit__(None, None, None)


# ------------------------------------------------------------------ 7. 健康检查


def test_health_reports_active_deepseek_provider(make_client) -> None:
    client = deepseek_client(make_client)
    try:
        response = client.get("/api/v1/health")
        body = response.json()
        assert body["status"] == "ok"
        assert body["ai"] == {
            "provider": "deepseek",
            "configured": True,
            "model": "deepseek-flash",
            "baseUrl": "https://api.deepseek.com",
            "keySource": "environment",
            "keyFingerprint": "sha256:" + hashlib.sha256(DEEPSEEK_KEY.encode()).hexdigest()[:12],
        }
        # qwen 块仍描述 DashScope，便于切换时对照；两个指纹不得混用
        assert body["qwen"]["configured"] is True
        assert body["qwen"]["model"] == "qwen-plus"
        assert body["ai"]["keyFingerprint"] != body["qwen"]["keyFingerprint"]
        assert DEEPSEEK_KEY not in response.text and QWEN_KEY not in response.text
    finally:
        client.__exit__(None, None, None)


def test_health_degraded_when_deepseek_key_missing(make_client) -> None:
    client = deepseek_client(make_client, deepseek_api_key="")
    try:
        body = client.get("/api/v1/health").json()
        assert body["status"] == "degraded"
        assert body["ai"]["provider"] == "deepseek"
        assert body["ai"]["configured"] is False
        assert body["ai"]["keySource"] == "missing"
        assert body["ai"]["keyFingerprint"] is None
        # DashScope 即使配置了，也不能替 DeepSeek 顶包
        assert body["qwen"]["configured"] is True
    finally:
        client.__exit__(None, None, None)


def test_root_reports_active_provider(make_client) -> None:
    client = deepseek_client(make_client)
    try:
        body = client.get("/").json()
        assert body["aiProvider"] == "deepseek"
        assert body["aiModel"] == "deepseek-flash"
        assert body["aiConfigured"] is True
        assert body["qwenConfigured"] is True
        assert DEEPSEEK_KEY not in str(body)
    finally:
        client.__exit__(None, None, None)