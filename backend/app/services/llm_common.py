"""各模型客户端共用的 JSON 解析。

Qwen 与 DeepSeek 都走 OpenAI 兼容的 chat/completions，返回体形状一致；
差异只在错误码与提示文案，所以这里把「剥代码块 + json.loads + 顶层必须是对象」
抽出来，由调用方传入自己的异常类，保证各自的错误 code 不被串用。
"""

from __future__ import annotations

import json
import re
from typing import Any

from .errors import APIError

FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_json_object(raw: str, error_cls: type[APIError]) -> dict[str, Any]:
    """解析模型返回的 JSON，容忍意外的 ```json 包裹与前后空白。"""
    text = FENCE_RE.sub("", (raw or "").strip()).strip()
    if not text:
        raise error_cls("模型返回了空内容")
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        # 只回显片段，避免把整段文本塞进日志 / 响应
        raise error_cls(
            f"模型输出不是合法 JSON（{exc.msg}，位置 {exc.pos}）",
            details={"head": text[:200]},
        ) from exc
    if not isinstance(parsed, dict):
        raise error_cls(f"模型输出顶层应为对象，实际是 {type(parsed).__name__}")
    return parsed