"""代理环境解析（绕开 httpx 0.28 对 NO_PROXY 里 `[::1]` 的解析缺陷）。

背景（实测）：httpx 0.28.1 会把 NO_PROXY 的每个条目当 URL 解析，
`NO_PROXY=localhost,127.0.0.1,[::1]` 会让 `httpx.Client()` 在构造阶段就抛
`InvalidURL: Invalid port: ':1]'` —— 连请求都发不出去，而且看起来像「连不上百炼」。

这里的处理原则：

1. 只读不改：绝不写 `os.environ`，也不删除用户任何代理配置；
2. 不粗暴关代理：仍然按 `HTTPS_PROXY / HTTP_PROXY` 走代理，只是我们自己解析；
3. 只放宽解析：能看懂 `[::1]`、`::1`、带端口的 host、`*`、逗号/空格混合分隔；
4. 出错要说清楚：代理配置写坏时抛 `QwenProxyConfigError`（本地配置问题），
   与真正的上游错误 `QwenUpstreamError` 区分开，绝不归因成 API Key 问题。
"""

from __future__ import annotations

import os
from typing import Mapping, Optional

# 大小写都要认，按 curl/requests 的惯例：小写优先于大写
_PROXY_VARS: tuple[tuple[str, str], ...] = (
    ("https_proxy", "HTTPS_PROXY"),
    ("http_proxy", "HTTP_PROXY"),
    ("all_proxy", "ALL_PROXY"),
)
_NO_PROXY_VARS: tuple[str, ...] = ("no_proxy", "NO_PROXY")
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0"})


def split_list(raw: str) -> list[str]:
    """NO_PROXY 允许逗号或空格分隔。"""
    return [item.strip() for item in raw.replace(",", " ").split() if item.strip()]


def normalize_host(entry: str) -> str:
    """把 `[::1]`、`http://localhost:8000`、`.example.com` 归一成可比较的主机名。

    这正是 httpx 0.28 会炸的地方：它把条目丢给 URL 解析器，
    `[::1]` 被切成 host=`:`、port=`1]`，于是 InvalidURL。
    """
    value = entry.strip()
    for scheme in ("http://", "https://"):
        if value.lower().startswith(scheme):
            value = value[len(scheme) :]
    value = value.split("/", 1)[0]
    if value.startswith("["):  # [::1] 或 [::1]:7890
        host, _, rest = value[1:].partition("]")
        return host.lower() + (f":{rest.lstrip(':')}" if rest.lstrip(":") else "")
    if value.count(":") == 1:  # host:port
        host, port = value.split(":", 1)
        return f"{host.lower()}:{port}" if port else host.lower()
    if value.count(":") > 1:  # 裸 IPv6，没写方括号
        return value.lower()
    return value.lower()


def parse_no_proxy(mapping: Mapping[str, str]) -> list[str]:
    """合并大小写 no_proxy，返回归一化后的条目（可能为空列表）。"""
    entries: list[str] = []
    for name in _NO_PROXY_VARS:
        raw = mapping.get(name)
        if raw:
            entries.extend(normalize_host(item) for item in split_list(raw))
    # 去重但保持顺序，方便日志里看出用户到底配了什么
    seen: set[str] = set()
    unique: list[str] = []
    for item in entries:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def strip_port(host: str) -> str:
    """127.0.0.1:8000 -> 127.0.0.1；裸 IPv6（::1）没有 host:port 结构，原样返回。"""
    return host.split(":", 1)[0] if host.count(":") == 1 else host


def host_matches(target_host: str, pattern: str) -> bool:
    if pattern == "*":
        return True
    if not pattern:
        return False
    bare = pattern.lstrip(".")
    if target_host == pattern or target_host == bare:
        return True
    # 后缀匹配：example.com / .example.com 命中 api.example.com
    return target_host.endswith("." + bare)


def should_bypass_proxy(target_host: str, no_proxy: list[str]) -> bool:
    """目标主机是否在代理之外直连（含本机回环，无论用户有没有写进 no_proxy）。"""
    host = strip_port(normalize_host(target_host))
    return any(host_matches(host, item) for item in no_proxy) or host in _LOCAL_HOSTS


def pick_proxy_url(scheme: str, mapping: Mapping[str, str]) -> Optional[str]:
    """按 https > http > all 的优先级挑代理；空串视为未配置。"""
    wanted = ("https_proxy", "HTTPS_PROXY") if scheme == "https" else ("http_proxy", "HTTP_PROXY")
    for names in (wanted, _PROXY_VARS[-1]):
        for name in names:
            value = (mapping.get(name) or "").strip()
            if value:
                return value if "://" in value else f"http://{value}"
    return None


def resolve_proxy(target_url: str, mapping: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """该目标地址该走哪个代理（None = 直连）。

    只关心 scheme://host，解析失败时宁可直连也不让请求炸掉。
    """
    env: Mapping[str, str] = mapping if mapping is not None else os.environ
    scheme = target_url.split("://", 1)[0].lower() if "://" in target_url else "https"
    host = target_url.split("://", 1)[1].split("/", 1)[0] if "://" in target_url else target_url
    if should_bypass_proxy(normalize_host(host), parse_no_proxy(env)):
        return None
    return pick_proxy_url(scheme, env)


def describe_proxy(target_url: str, mapping: Optional[Mapping[str, str]] = None) -> str:
    """给日志用的一句话：走代理还是直连，以及是哪几条 no_proxy 起作用。"""
    env: Mapping[str, str] = mapping if mapping is not None else os.environ
    proxy = resolve_proxy(target_url, env)
    entries = parse_no_proxy(env)
    shown = ", ".join(entries) if entries else "（未设置）"
    if proxy:
        # 代理 URL 可能带 user:pass，只输出 host:port
        safe = proxy.split("://", 1)[-1].split("@")[-1]
        return f"经代理 {safe}（no_proxy={shown}）"
    return f"直连（no_proxy={shown}）"
