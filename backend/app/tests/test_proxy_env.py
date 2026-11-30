"""NO_PROXY / 代理环境兼容。

覆盖 ApocNote 自己的代理解析与客户端装配：
- NO_PROXY 支持逗号 / 空格 / IPv6 方括号写法，公网请求不会被错误直连；
- 回环地址始终直连；
- QwenClient 显式 trust_env=False，自己决定是否挂代理；
- 写坏的代理地址归为 qwen_proxy_error，不误判成密钥或上游错误。

不把任何第三方库在特定版本下的异常行为当成契约。
"""

from __future__ import annotations

import asyncio
from typing import Awaitable, Callable

import pytest
from fastapi.testclient import TestClient

from .conftest import GENERATE_BODY
from app.services.proxy_env import (
    describe_proxy,
    normalize_host,
    parse_no_proxy,
    resolve_proxy,
    should_bypass_proxy,
    split_list,
)
from app.services.qwen_service import QwenClient

TARGET = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"


def run(coro: Callable[[], Awaitable[None]]) -> None:
    """测试里同步驱动协程，避免依赖 pytest-asyncio 的事件循环配置。"""
    asyncio.run(coro())


def clear_proxy_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize(
    "env",
    [
        {},  # NO_PROXY 不存在
        {"NO_PROXY": ""},  # NO_PROXY 为空
        {"NO_PROXY": "localhost"},  # 只排除 localhost，公网照常走代理
        {"NO_PROXY": "127.0.0.1"},
        {"NO_PROXY": "::1"},
        {"NO_PROXY": "[::1]"},  # httpx 会崩的写法，我们正常处理
        {"NO_PROXY": "localhost,127.0.0.1,[::1]"},
        {"no_proxy": "localhost", "NO_PROXY": "[::1],.internal.corp"},  # 大小写同时存在
    ],
)
def test_public_target_still_uses_proxy(env: dict[str, str]) -> None:
    """这些 no_proxy 写法都不能把百炼请求变成直连，更不能让它崩掉。"""
    mapping = {"HTTPS_PROXY": "http://127.0.0.1:7890", **env}
    assert resolve_proxy(TARGET, mapping) == "http://127.0.0.1:7890"


@pytest.mark.parametrize(
    "env",
    [
        {"NO_PROXY": "*"},
        {"NO_PROXY": "dashscope.aliyuncs.com"},
        {"NO_PROXY": ".aliyuncs.com"},
        {"no_proxy": "dashscope.aliyuncs.com"},
    ],
)
def test_excluded_hosts_bypass_proxy(env: dict[str, str]) -> None:
    mapping = {"HTTPS_PROXY": "http://127.0.0.1:7890", **env}
    assert resolve_proxy(TARGET, mapping) is None


def test_ipv6_entries_never_break_matching() -> None:
    """::1 / [::1] 只影响本机回环，不能把公网请求带偏，也不能抛异常。"""
    for raw in ("::1", "[::1]", "[::1]:7890", "localhost, [::1] ,127.0.0.1"):
        entries = parse_no_proxy({"NO_PROXY": raw})
        assert entries
        assert not should_bypass_proxy("dashscope.aliyuncs.com", entries)
    # 本机地址永远直连，不管 no_proxy 有没有写
    assert should_bypass_proxy("localhost", [])
    assert should_bypass_proxy("::1", parse_no_proxy({"NO_PROXY": "[::1]"}))
    assert should_bypass_proxy("127.0.0.1:8000", parse_no_proxy({"NO_PROXY": "::1"}))


def test_normalize_host_forms() -> None:
    assert normalize_host("[::1]") == "::1"
    assert normalize_host("[::1]:7890") == "::1:7890"
    assert normalize_host("::1") == "::1"
    assert normalize_host("http://localhost:8000/x") == "localhost:8000"
    assert normalize_host("API.Example.com") == "api.example.com"
    assert normalize_host("127.0.0.1") == "127.0.0.1"


def test_split_list_accepts_comma_and_space() -> None:
    assert split_list(" localhost ,127.0.0.1[::1]  ") == ["localhost", "127.0.0.1[::1]"]
    assert split_list("a,b c") == ["a", "b", "c"]


def test_lowercase_proxy_wins_over_uppercase() -> None:
    mapping = {"https_proxy": "http://127.0.0.1:7890", "HTTPS_PROXY": "http://127.0.0.1:8888"}
    assert resolve_proxy(TARGET, mapping) == "http://127.0.0.1:7890"


def test_proxy_without_scheme_is_normalised() -> None:
    assert resolve_proxy(TARGET, {"HTTPS_PROXY": "127.0.0.1:7890"}) == "http://127.0.0.1:7890"


def test_describe_proxy_never_leaks_proxy_credentials_or_keys() -> None:
    mapping = {"HTTPS_PROXY": "http://user:pass@127.0.0.1:7890", "NO_PROXY": "[::1]"}
    text = describe_proxy(TARGET, mapping)
    assert "pass" not in text and "user" not in text
    assert "127.0.0.1:7890" in text
    assert "::1" in text


# ------------------------------------------------------------------ 真实客户端


def test_bracketed_ipv6_no_proxy_does_not_break_apocnote_client(
    monkeypatch: pytest.MonkeyPatch, settings_factory
) -> None:
    """NO_PROXY 里出现 [::1] 时，ApocNote 自己解析并建客户端，不把解析权交给 httpx。

    这是 ApocNote 的行为契约：客户端一定能建出来，且没有代理时保持直连。
    """
    clear_proxy_env(monkeypatch)
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1,[::1]")
    client = QwenClient(settings_factory())

    async def scenario() -> None:
        try:
            http = await client._http()
            assert http._trust_env is False
            assert http._mounts == {}
        finally:
            await client.aclose()

    run(scenario)


def test_poisoned_no_proxy_still_builds_client_and_keeps_proxy(
    monkeypatch: pytest.MonkeyPatch, settings_factory
) -> None:
    """业务客户端：`[::1]` 不再让构造崩掉，且仍然按我们的解析结果走代理（没有粗暴直连）。"""
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1,[::1]")
    monkeypatch.setenv("no_proxy", "localhost,127.0.0.1,[::1]")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:7890")
    client = QwenClient(settings_factory())

    async def scenario() -> None:
        try:
            http = await client._http()
            assert http._trust_env is False  # 不再让 httpx 自己去解析 NO_PROXY
            assert list(http._mounts.values())  # 显式挂载 = 用户配的代理还在生效
        finally:
            await client.aclose()

    run(scenario)


def test_no_proxy_entry_for_bailian_switches_client_to_direct(
    monkeypatch: pytest.MonkeyPatch, settings_factory
) -> None:
    """用户明确把 dashscope.aliyuncs.com 写进 no_proxy 时，我们尊重它，改直连。"""
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1,[::1],dashscope.aliyuncs.com")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:7890")
    client = QwenClient(settings_factory())

    async def scenario() -> None:
        try:
            http = await client._http()
            assert http._mounts == {}
        finally:
            await client.aclose()

    run(scenario)


@pytest.mark.parametrize(
    "broken_proxy, reason",
    [
        ("http://127.0.0.1:notaport", "InvalidURL"),
        ("http://[::1", "InvalidURL"),
        ("garbage://127.0.0.1:7890", "ValueError"),
        ("socks5://127.0.0.1:7890", "ImportError"),
    ],
)
def test_broken_proxy_is_reported_as_proxy_error_not_auth_or_upstream(
    monkeypatch: pytest.MonkeyPatch, settings_factory, broken_proxy: str, reason: str
) -> None:
    """写坏的代理地址必须归到 qwen_proxy_error，不能被误判成密钥或百炼的问题。"""
    from app.services.errors import QwenAuthError, QwenProxyError, QwenUpstreamError

    monkeypatch.setenv("HTTPS_PROXY", broken_proxy)
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1,[::1]")
    client = QwenClient(settings_factory())

    async def scenario() -> None:
        try:
            with pytest.raises(QwenProxyError) as info:
                await client.complete_json([{"role": "user", "content": "hi"}])
        finally:
            await client.aclose()
        message = str(info.value)
        assert reason in message
        assert "与 DASHSCOPE_API_KEY 无关" in message
        assert "sk-test-fake-key-for-unit-tests" not in message
        assert not isinstance(info.value, (QwenAuthError, QwenUpstreamError))

    run(scenario)


def test_generate_endpoint_returns_qwen_proxy_error(
    monkeypatch: pytest.MonkeyPatch, settings_factory
) -> None:
    """接口层：代理坏了要返回 502 qwen_proxy_error，并且一条笔记都不写库。"""
    from sqlalchemy import func, select

    from app.main import create_app
    from app.models.db import NoteRecord

    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:notaport")
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1,[::1]")
    with TestClient(create_app(settings_factory())) as test_client:  # 不传 transport = 真实出站路径
        response = test_client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 502
        body = response.json()["error"]
        assert body["code"] == "qwen_proxy_error"
        assert "代理" in body["message"]
        assert "sk-test-fake-key-for-unit-tests" not in response.text
        with test_client.app.state.db.session_factory() as session:
            assert session.scalar(select(func.count()).select_from(NoteRecord)) == 0


def test_qwen_proxy_error_is_not_mixed_with_auth_or_upstream() -> None:
    from app.services.errors import QwenAuthError, QwenProxyError, QwenUpstreamError

    exc = QwenProxyError("代理不可用")
    assert exc.code == "qwen_proxy_error"
    assert exc.status_code == 502
    assert not isinstance(exc, (QwenAuthError, QwenUpstreamError))
