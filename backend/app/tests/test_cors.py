"""CORS 与局域网 / 手机演示（第七阶段）。

约定：
- 默认只放行本机开发地址（localhost / 127.0.0.1:5173）；
- 手机通过局域网 IP 访问时，必须把该地址显式写进 CORS_ORIGINS，后端才放行；
- 不使用 *，也不通过关闭 CORS 来「解决」手机访问问题。
"""

from __future__ import annotations

from fastapi.testclient import TestClient

LOCAL_ORIGIN = "http://localhost:5173"
LOOPBACK_ORIGIN = "http://127.0.0.1:5173"
LAN_ORIGIN = "http://192.168.1.100:5173"


def cors_headers(response) -> dict[str, str]:
    return {key.lower(): value for key, value in response.headers.items()}


def test_default_local_origins_are_allowed(make_client) -> None:
    client: TestClient = make_client(cors_origins=[LOCAL_ORIGIN, LOOPBACK_ORIGIN])
    for origin in (LOCAL_ORIGIN, LOOPBACK_ORIGIN):
        response = client.get("/api/v1/health", headers={"Origin": origin})
        assert response.status_code == 200
        assert cors_headers(response).get("access-control-allow-origin") == origin


def test_unconfigured_origin_is_not_allowed(make_client) -> None:
    client: TestClient = make_client(cors_origins=[LOCAL_ORIGIN])
    response = client.get("/api/v1/health", headers={"Origin": LAN_ORIGIN})
    assert response.status_code == 200, "普通请求不会因为 CORS 被拦截，但响应不应带放行头"
    assert "access-control-allow-origin" not in cors_headers(response)


def test_configured_lan_origin_is_allowed_for_get_and_preflight(make_client) -> None:
    client: TestClient = make_client(cors_origins=[LOCAL_ORIGIN, LAN_ORIGIN])

    response = client.get("/api/v1/health", headers={"Origin": LAN_ORIGIN})
    assert response.status_code == 200
    assert cors_headers(response).get("access-control-allow-origin") == LAN_ORIGIN

    preflight = client.options(
        "/api/v1/notes/generate",
        headers={
            "Origin": LAN_ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert preflight.status_code == 200
    headers = cors_headers(preflight)
    assert headers.get("access-control-allow-origin") == LAN_ORIGIN
    assert "POST" in headers.get("access-control-allow-methods", "")


def test_lan_preflight_is_rejected_when_not_configured(make_client) -> None:
    client: TestClient = make_client(cors_origins=[LOCAL_ORIGIN])
    preflight = client.options(
        "/api/v1/notes/generate",
        headers={
            "Origin": LAN_ORIGIN,
            "Access-Control-Request-Method": "POST",
        },
    )
    assert preflight.status_code == 400, "未配置的 Origin 预检必须被拒绝"
    assert "access-control-allow-origin" not in cors_headers(preflight)


def test_wildcard_is_not_used_by_default(make_client) -> None:
    client: TestClient = make_client()
    response = client.get("/api/v1/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in cors_headers(response)
    assert "*" not in cors_headers(response).get("access-control-allow-origin", "")
