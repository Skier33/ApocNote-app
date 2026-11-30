#!/usr/bin/env python3
"""本地大模型模拟端点（只用于联调 / 验收，不属于业务代码）。

它的作用：在没有真实 DASHSCOPE_API_KEY / DEEPSEEK_API_KEY 时，仍然能让 ApocNote 后端跑
**完整的生产代码路径**——真实的 uvicorn 进程、真实的 httpx 网络请求、真实的 JSON 解析、
Pydantic 校验、SQLite 落库。被模拟的只有「模型返回什么内容」这一件事，
后端代码里没有任何 Mock 分支。

注意：这里返回 PASSED 只代表「链路通」，**不代表真实模型可用**；
真实密钥验证必须不经过本脚本、直接连官方端点。

用法：
    python scripts/fake_bailian.py --port 8010

    # Qwen（AI_PROVIDER=qwen）
    DASHSCOPE_API_KEY=sk-local-test \
    DASHSCOPE_BASE_URL=http://127.0.0.1:8010/compatible-mode/v1 \
    python scripts/live_check.py

    # DeepSeek（AI_PROVIDER=deepseek）
    AI_PROVIDER=deepseek DEEPSEEK_API_KEY=sk-local-test \
    DEEPSEEK_BASE_URL=http://127.0.0.1:8010 \
    python scripts/live_check.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uvicorn  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402

from app.tests.conftest import FAKE_CONCISE_DRAFT, FAKE_DRAFT  # noqa: E402

app = FastAPI(title="Fake LLM endpoint (local harness)")


async def _completion(request: Request) -> dict:
    body = await request.json()
    messages = body.get("messages", [])
    user_text = messages[-1]["content"] if messages else ""
    mode = "concise" if "mode=concise" in user_text else "detailed"
    draft = FAKE_CONCISE_DRAFT if mode == "concise" else FAKE_DRAFT
    return {
        "id": "chatcmpl-local",
        "model": body.get("model", "unknown-local-model"),
        "choices": [
            {"index": 0, "message": {"role": "assistant", "content": json.dumps(draft, ensure_ascii=False)}, "finish_reason": "stop"}
        ],
        "usage": {"prompt_tokens": 1200, "completion_tokens": 900, "total_tokens": 2100},
    }


@app.post("/compatible-mode/v1/chat/completions")
async def bailian_completions(request: Request) -> dict:
    """Qwen 的 OpenAI 兼容端点。"""
    return await _completion(request)


@app.post("/chat/completions")
async def deepseek_completions(request: Request) -> dict:
    """DeepSeek 的 OpenAI 兼容端点（DEEPSEEK_BASE_URL=http://127.0.0.1:8010）。"""
    return await _completion(request)


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
