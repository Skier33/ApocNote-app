#!/usr/bin/env python3
"""真实大模型验证脚本（Qwen / DeepSeek，由 AI_PROVIDER 决定）—— 第三阶段版。

用法：
    cd backend
    cp .env.example .env      # 填入 DASHSCOPE_API_KEY 或 DEEPSEEK_API_KEY（脚本不会自动生成、猜测或去别处找密钥）
    # AI_PROVIDER=qwen（默认）或 AI_PROVIDER=deepseek
    python scripts/live_check.py

退出码：
    0  REAL_AI_TEST=PASSED   —— 真实调用全部通过
    1  REAL_AI_TEST=FAILED   —— 任一步失败（会打印后端给出的具体原因）
    3  REAL_AI_TEST=SKIPPED  —— 没配密钥，什么都没验证（不是通过）

与业务的一致性：
    - 配置：走 app.config.get_settings()，即「进程环境变量 > backend/.env > 默认值」；
    - 出站：走 app.services.ai_client.build_ai_client()，且不注入 transport，
      与 POST /api/v1/notes/generate 用的是同一套请求构造、错误分类与代理逻辑；
    - 数据：笔记链路只写 backend/data/live_check.db 这块隔离库，
      跑完默认删除，绝不碰正式的 data/apocnote.db。

本脚本刻意**不导入 pytest 里的任何 Mock 装置**，宁可自带一段手写课堂文本，
也不给「用假数据冒充真实模型」留任何余地。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import BACKEND_DIR, Settings, get_settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models.schemas import ClassNote  # noqa: E402
from app.services.ai_client import build_ai_client  # noqa: E402
from app.services.contract import NULLABLE_BY_CONTRACT  # noqa: E402
from app.services.errors import APIError  # noqa: E402
from app.services.proxy_env import describe_proxy  # noqa: E402

LIVE_DB = BACKEND_DIR / "data" / "live_check.db"

# 与 backend/app/tests/test_generate.py 同源的那段 146 字课堂转录（手写、非模型生成）
SEGMENTS = [
    {"start": 0, "end": 8, "speaker": "教师", "text": "今天我们学习函数的极限。"},
    {
        "start": 8,
        "end": 41,
        "speaker": "教师",
        "text": "首先需要理解极限的定义。当 x 趋近于 a 时，如果函数 f(x) 无限趋近于一个确定的数 A，"
        "那么就称 A 是函数在 x 趋近于 a 时的极限。",
    },
    {
        "start": 41,
        "end": 52,
        "speaker": "教师",
        "text": "接下来讲一个重要例子：求当 x 趋近于 0 时，sin(x)/x 的极限。",
    },
    {"start": 52, "end": 63, "speaker": "教师", "text": "利用重要极限公式，我们知道这个极限等于 1。"},
]

CLASS_BODY: dict[str, Any] = {
    "courseName": "高等数学",
    "chapterLabel": "函数的极限",
    "style": "standard",
    "mode": "detailed",
    "file": {"name": "高数第1讲.mp3", "size": 4213567, "type": "audio/mpeg", "kind": "audio", "duration": 63},
    "transcript": {
        "text": "\n".join(seg["text"] for seg in SEGMENTS),
        "duration": 63,
        "segments": SEGMENTS,
    },
}

class CheckError(RuntimeError):
    """一步失败，带上给用户看的中文原因。"""


def check(condition: bool, step: str, detail: str) -> None:
    if not condition:
        raise CheckError(f"{step}：{detail}")


def find_illegal_nulls(node: Any, path: str = "$") -> list[str]:
    """响应体里除了 answer / solution，任何 null 都违反前端 `field?: T` 的契约。"""
    bad: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            here = f"{path}.{key}"
            if value is None:
                if key not in NULLABLE_BY_CONTRACT:
                    bad.append(here)
            else:
                bad.extend(find_illegal_nulls(value, here))
    elif isinstance(node, list):
        for index, item in enumerate(node):
            bad.extend(find_illegal_nulls(item, f"{path}[{index}]"))
    return bad


def active_target(conf: Settings) -> str:
    if conf.ai_provider == "deepseek":
        return conf.deepseek_chat_completions_url
    return conf.chat_completions_url


def show_config(conf: Settings) -> None:
    target = active_target(conf)
    if conf.ai_provider == "deepseek":
        model_tokens = f"{conf.deepseek_timeout_seconds:.0f}s / {conf.deepseek_max_tokens}"
    else:
        model_tokens = f"{conf.qwen_timeout_seconds:.0f}s / {conf.qwen_max_tokens}"
    print(f"[config] AI_PROVIDER      = {conf.ai_provider}")
    print(f"[config] env_file         = {conf.model_config.get('env_file')}")
    print(
        f"[config] {conf.ai_key_env_name} = "
        f"{conf.ai_key_fingerprint() or '（未配置）'}（sha256 前 12 位，不输出原文）"
    )
    print(f"[config] 模型             = {conf.ai_model}")
    print(f"[config] base_url         = {conf.ai_base_url}")
    print(f"[config] 请求地址          = {target}")
    print(f"[config] 超时 / max_tokens = {model_tokens}")
    if conf.ai_provider == "deepseek":
        print(f"[config] thinking         = {conf.deepseek_thinking}")
    print(f"[config] 出站方式          = {describe_proxy(target)}")
    if urlparse(target).hostname in {"localhost", "127.0.0.1", "::1"}:
        print(
            "[warn] 请求地址指向本机：若配合 scripts/fake_bailian.py 联调，"
            "PASSED 只代表链路通，不代表真实模型可用；真实验收必须连官方端点。"
        )


def minimal_real_call(conf: Settings) -> None:
    """一次最小真实请求：只验 HTTP 200 + JSON 解析 + 鉴权可用，不产生任何笔记。"""
    client = build_ai_client(conf)  # 不传 transport —— 与业务完全相同的真实出站路径

    async def scenario() -> dict[str, Any]:
        try:
            return await client.complete_json(
                [
                    {"role": "system", "content": "你是连接自检程序，只输出 JSON 对象。"},
                    {"role": "user", "content": '返回 {"pong":"ApocNote"}，不要任何解释。'},
                ]
            )
        finally:
            await client.aclose()

    print("[step] 最小真实请求（provider=%s model=%s）…" % (client.provider, client.model_name))
    parsed = asyncio.run(scenario())
    # complete_json 已经把「非 200 / 非 JSON / 空内容 / 被截断 / 填成空格」全部转成异常，
    # 走到这里就说明：真实 HTTP 往返成功 + 密钥被上游接受 + JSON 能解析。
    check(isinstance(parsed, dict), "最小真实请求", f"返回顶层不是 JSON 对象，实际是 {type(parsed).__name__}")
    print(f"[ok] 真实模型连通，模型回：{json.dumps(parsed, ensure_ascii=False)[:160]}")


def note_flow(conf: Settings, keep_db: bool) -> None:
    """完整业务链路（生成 → 契约校验 → 落库读取 → 编辑），只写隔离库。"""
    live = Settings(database_url=f"sqlite:///{LIVE_DB}")  # 重新读同一份 .env / 环境变量
    check(
        live.ai_provider == conf.ai_provider,
        "隔离配置",
        f"隔离库的 Settings 读到的 provider（{live.ai_provider}）与当前（{conf.ai_provider}）不一致",
    )
    check(
        live.ai_key_fingerprint() == conf.ai_key_fingerprint(),
        "隔离配置",
        "live_check.db 用的 Settings 没读到同一把密钥，说明 .env 与环境变量优先级有出入",
    )
    if LIVE_DB.exists():
        LIVE_DB.unlink()

    with TestClient(create_app(live)) as http:  # create_app 不传 transport = 生产路径
        check(http.app.state.ai._transport is None, "隔离配置", "客户端被注入了测试 transport，本次结果不能算真实调用")

        health = http.get("/api/v1/health")
        check(health.status_code == 200, "health", f"HTTP {health.status_code} {health.text[:200]}")
        body = health.json()
        check(
            "ai" in body and body["ai"]["configured"] is True,
            "health",
            f"后端没认为密钥已配置：{body}",
        )
        check(body["ai"]["provider"] == conf.ai_provider, "health", f"health 报的提供商不对：{body['ai']}")
        keys = [k for k in (conf.dashscope_api_key.strip(), conf.deepseek_api_key.strip()) if k]
        check(
            all(k not in health.text for k in keys),
            "health",
            "健康检查响应里出现了密钥原文，必须立刻修复",
        )
        print(f"[ok] health：db={body.get('database')} ai={body.get('ai')}")

        response = http.post("/api/v1/notes/generate", json=CLASS_BODY)
        if response.status_code != 200:
            detail = response.text[:600]
            raise CheckError(f"generate：HTTP {response.status_code} {detail}")
        payload = response.json()
        try:
            note = ClassNote.model_validate(payload)
        except Exception as exc:  # noqa: BLE001 - 脚本要把契约细节原样打印
            raise CheckError(f"Pydantic 契约校验：{exc}") from exc
        bad = find_illegal_nulls(payload)
        check(not bad, "null 契约", f"响应里出现了 TS 可选字段的 null：{bad[:8]}")
        check(payload.get("classQuestions") == [], "课堂题目", "题目抽取链未接入，classQuestions 必须是空数组")
        check("classQuestions" in payload, "课堂题目", "classQuestions 应显式返回空数组而不是省略")
        blocks = sum(len(chapter.blocks) for chapter in note.chapters)
        print(
            f"[ok] 真实生成：{note.id} 章节={len(note.chapters)} block={blocks} "
            f"关键词={len(note.keywords)} 要点={len(note.key_takeaways)} 标题={note.title}"
        )

        fetched = http.get(f"/api/v1/notes/{note.id}")
        check(fetched.status_code == 200, "读取", f"HTTP {fetched.status_code} {fetched.text[:200]}")
        check(fetched.json() == payload, "读取", "SQLite 重读的响应与生成时的响应不一致，持久化存在字段丢失")
        print(f"[ok] SQLite 重读一致（库：{live.database_url}）")

        patched = http.patch(f"/api/v1/notes/{note.id}", json={"title": "函数的极限（人工订正）"})
        check(patched.status_code == 200, "PATCH", f"HTTP {patched.status_code} {patched.text[:300]}")
        check(patched.json()["title"] == "函数的极限（人工订正）", "PATCH", f"标题没保存：{patched.json().get('title')}")
        check(
            patched.json()["updatedAt"] > fetched.json()["updatedAt"],
            "PATCH",
            "updatedAt 未刷新",
        )
        print("[ok] PATCH 编辑保存生效")

        missing = http.get("/api/v1/notes/note_does_not_exist")
        check(
            missing.status_code == 404 and missing.json()["error"]["code"] == "note_not_found",
            "404",
            missing.text[:200],
        )
        job_id = response.headers.get("X-ApocNote-Job-Id")
        check(bool(job_id), "任务号", "响应头缺少 X-ApocNote-Job-Id")
        job = http.get(f"/api/v1/jobs/{job_id}")
        check(job.status_code == 200, "任务状态", job.text[:200])
        view = job.json()
        check(
            view["status"] == "success" and view.get("noteId") == note.id,
            "任务状态",
            json.dumps(view, ensure_ascii=False)[:240],
        )
        print(f"[ok] 404 与任务状态正常（job={job_id}）")

    if not keep_db and LIVE_DB.exists():
        LIVE_DB.unlink()
        print(f"[ok] 已删除隔离库 {LIVE_DB}")
    else:
        print(f"[info] 隔离库保留在 {LIVE_DB}（正式库 data/apocnote.db 全程未被读写）")


def main() -> int:
    parser = argparse.ArgumentParser(description="ApocNote 真实大模型验证（不写正式笔记）")
    parser.add_argument("--keep-db", action="store_true", help=f"保留隔离库 {LIVE_DB}")
    parser.add_argument("--skip-note-flow", action="store_true", help="只发一次最小请求，不跑生成链路（省额度）")
    args = parser.parse_args()

    conf = get_settings()
    show_config(conf)
    if not conf.ai_configured:
        print()
        print("REAL_AI_TEST=SKIPPED")
        print(f"PROVIDER={conf.ai_provider}")
        print(f"REASON={conf.ai_key_env_name}_NOT_CONFIGURED")
        print(
            "[提示] 本脚本不会自动生成、猜测或从别处搜索密钥。"
            f"请复制 backend/.env.example 为 backend/.env 并填入 {conf.ai_key_env_name}"
            "（或导出同名环境变量）后重跑；切换提供商请设置 AI_PROVIDER=qwen|deepseek。"
        )
        return 3

    try:
        minimal_real_call(conf)
        if args.skip_note_flow:
            print("[info] 已跳过生成链路（--skip-note-flow）")
        else:
            note_flow(conf, args.keep_db)
    except APIError as exc:
        print(f"\n[FAIL] {exc.code}（HTTP {exc.status_code}）：{exc.message}")
        print("REAL_AI_TEST=FAILED")
        return 1
    except CheckError as exc:
        print(f"\n[FAIL] {exc}")
        print("REAL_AI_TEST=FAILED")
        return 1
    finally:
        # 失败中途退出也要把隔离库清掉，正式库 data/apocnote.db 从头到尾没被打开过
        if not args.keep_db and LIVE_DB.exists():
            LIVE_DB.unlink()

    print()
    print("REAL_AI_TEST=PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
