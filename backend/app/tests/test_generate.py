"""POST /api/v1/notes/generate：契约、真实调用形状、任务状态、落库。"""

from __future__ import annotations

import re
from typing import Any

from fastapi.testclient import TestClient

from app.models.schemas import ClassNote
from app.services.note_service import note_to_payload
from app.tests.conftest import FAKE_CONCISE_DRAFT, FAKE_DRAFT, GENERATE_BODY

CAMEL_KEYS = {
    "id",
    "title",
    "courseId",
    "courseName",
    "chapterLabel",
    "lessonDate",
    "style",
    "mode",
    "summary",
    "keywords",
    "teacher",
    "audioDuration",
    "chapters",
    "keyTakeaways",
    "createdAt",
    "updatedAt",
}


def _collect_ids(note: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    for chapter in note["chapters"]:
        ids.append(chapter["id"])
        for block in chapter["blocks"]:
            ids.append(block["id"])
            for item in block.get("items", []):
                if isinstance(item, dict) and "id" in item:
                    ids.append(item["id"])
    return ids


def test_generate_returns_class_note(client: TestClient, generated_note: dict[str, Any]) -> None:
    assert CAMEL_KEYS.issubset(generated_note.keys())
    # 不能混进 snake_case 字段
    for snake in ("course_id", "lesson_date", "audio_duration", "key_takeaways", "created_at"):
        assert snake not in generated_note
    assert generated_note["courseId"] == "course-physics-3-5"
    assert generated_note["courseName"] == GENERATE_BODY["courseName"]
    assert generated_note["chapterLabel"] == GENERATE_BODY["chapterLabel"]
    assert generated_note["style"] == "standard"
    assert generated_note["mode"] == "detailed"
    assert generated_note["audioDuration"] == 500
    assert re.match(r"^\d{4}-\d{2}-\d{2}$", generated_note["lessonDate"])
    assert generated_note["id"].startswith("note_")
    assert generated_note["createdAt"] == generated_note["updatedAt"]


def test_class_questions_stay_empty(client: TestClient, generated_note: dict[str, Any]) -> None:
    """第二阶段没有完整抽取链，课堂题目必须是空数组，而不是从摘要编出来的题。"""
    assert generated_note["classQuestions"] == []


def test_ids_are_assigned_and_unique(generated_note: dict[str, Any]) -> None:
    ids = _collect_ids(generated_note)
    assert ids and all(ids)
    assert len(ids) == len(set(ids))


def test_formula_refs_point_to_existing_formulas(generated_note: dict[str, Any]) -> None:
    formula_ids = {
        item["id"]
        for chapter in generated_note["chapters"]
        for block in chapter["blocks"]
        if block["type"] == "formula"
        for item in block["items"]
    }
    for chapter in generated_note["chapters"]:
        for block in chapter["blocks"]:
            if block["type"] != "knowledge":
                continue
            for item in block["items"]:
                for ref in item.get("formulaRefs") or []:
                    assert ref in formula_ids


def test_note_keeps_transcript_and_source(generated_note: dict[str, Any]) -> None:
    assert len(generated_note["transcript"]) == len(GENERATE_BODY["transcript"]["segments"])
    assert generated_note["source"]["name"] == "物理第16章.mp3"


def test_qwen_request_is_openai_compatible(client: TestClient, stub: Any, generated_note: dict[str, Any]) -> None:
    assert len(stub.calls) == 1
    request = stub.calls[0]
    assert str(request.url).endswith("/chat/completions")
    assert request.headers["authorization"] == "Bearer sk-test-fake-key-for-unit-tests"
    payload = stub.bodies[0]
    assert payload["model"] == "qwen-plus"
    assert payload["response_format"] == {"type": "json_object"}
    assert payload["messages"][0]["role"] == "system"
    user_text = payload["messages"][1]["content"]
    # 课堂原文与风格 / 详略要求都必须进 prompt
    assert "动量守恒定律" in user_text
    assert "style=standard" in user_text
    assert "mode=detailed" in user_text
    assert "0.4 千克" in user_text  # 转录片段按时间戳带上


def test_job_status_after_success(client: TestClient, generated_note: dict[str, Any], stub: Any) -> None:
    job_id = client.post("/api/v1/notes/generate", json=GENERATE_BODY).headers["X-ApocNote-Job-Id"]
    job = client.get(f"/api/v1/jobs/{job_id}").json()
    assert job["jobId"] == job_id
    assert job["status"] == "success"
    assert job["noteId"] is not None
    assert job["percent"] == 100
    assert job["logs"]


def test_generate_persists_and_is_readable(client: TestClient, generated_note: dict[str, Any]) -> None:
    again = client.get(f"/api/v1/notes/{generated_note['id']}")
    assert again.status_code == 200
    assert again.json() == generated_note
    listing = client.get("/api/v1/notes").json()
    assert [row["id"] for row in listing] == [generated_note["id"]]


def test_concise_mode_supported(client: TestClient, stub: Any) -> None:
    stub.queue_draft(FAKE_CONCISE_DRAFT)
    body = {**GENERATE_BODY, "mode": "concise"}
    response = client.post("/api/v1/notes/generate", json=body)
    assert response.status_code == 200, response.text
    note = response.json()
    assert note["mode"] == "concise"
    assert len(note["chapters"]) == 2


def test_concise_mode_rejects_overlong_output(client: TestClient, stub: Any) -> None:
    """detailed 级的长笔记直接当作 concise 交上来 → 判定密度不达标，不返回假成功。"""
    stub.queue_draft(FAKE_DRAFT)
    stub.queue_draft(FAKE_DRAFT)
    body = {**GENERATE_BODY, "mode": "concise"}
    response = client.post("/api/v1/notes/generate", json=body)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "note_quality_rejected"
    assert len(stub.calls) == 2  # 一次生成 + 一次修复重试
    assert client.get("/api/v1/notes").json() == []  # 不合格的内容不落库
    assert len(stub.calls) == 2


def test_detailed_mode_rejects_thin_output(client: TestClient, stub: Any) -> None:
    stub.queue_draft({"title": "太薄", "summary": "一句话", "keywords": ["a", "b"],
                      "chapters": [{"title": "唯一章节", "blocks": [{"type": "list", "items": ["短"]}]}],
                      "keyTakeaways": ["少"]})
    stub.queue_draft(FAKE_DRAFT)
    response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
    assert response.status_code == 200, response.text
    assert len(stub.calls) == 2  # 第一次被判密度不足，第二次纠正后成功


def test_missing_transcript_is_rejected(client: TestClient, stub: Any) -> None:
    body = {k: v for k, v in GENERATE_BODY.items() if k != "transcript"}
    response = client.post("/api/v1/notes/generate", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"
    assert stub.calls == []


def test_unknown_style_is_rejected(client: TestClient) -> None:
    response = client.post("/api/v1/notes/generate", json={**GENERATE_BODY, "style": "cute"})
    assert response.status_code == 422
    assert "style" in str(response.json()["error"]["details"])


def _null_paths(value: Any, path: str = "") -> list[str]:
    """列出响应体里所有值为 null 的字段路径（契约里 answer/solution 允许 null）。"""
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            here = f"{path}.{key}" if path else key
            if item is None:
                found.append(here)
            else:
                found.extend(_null_paths(item, here))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(_null_paths(item, f"{path}[{index}]"))
    return found


def test_http_json_never_puts_null_into_ts_optional_fields(
    client: TestClient, generated_note: dict[str, Any]
) -> None:
    """前端 ClassNote 里 `field?: T` 的字段不能收到 null（tsc 结构探针实测报过 12 处）。"""
    assert _null_paths(generated_note) == []

    stored = client.get(f"/api/v1/notes/{generated_note['id']}").json()
    assert _null_paths(stored) == []

    cleared = client.patch(
        f"/api/v1/notes/{generated_note['id']}", json={"homework": None}
    ).json()
    assert _null_paths(cleared) == []
    assert "homework" not in cleared


def test_generated_and_stored_and_http_payloads_are_identical(
    client: TestClient, generated_note: dict[str, Any]
) -> None:
    """三个口径必须一致：模型组装后的 payload、入库 JSON、HTTP 响应体。"""
    note = ClassNote.model_validate(generated_note)
    assert note_to_payload(note) == generated_note
    assert client.get(f"/api/v1/notes/{generated_note['id']}").json() == generated_note


SHORT_GAOSHU_BODY: dict[str, Any] = {
    "courseName": "高等数学",
    "chapterLabel": "函数的极限",
    "style": "standard",
    "mode": "detailed",
    "transcript": {
        "text": "今天我们学习函数的极限。",
        "duration": 63,
        "segments": [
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
        ],
    },
}

# 完全只依据上面 146 字课堂文本、没有一句课外补充的 detailed 笔记（约 380 字 / 2 章节）
FAITHFUL_SHORT_DRAFT: dict[str, Any] = {
    "title": "函数的极限",
    "teacher": "",
    "summary": "本节课学习函数极限的定义，并用课堂给出的重要极限求出 sin(x)/x 在 x→0 时的极限。",
    "keywords": ["函数的极限", "趋近", "重要极限", "sin x / x"],
    "chapters": [
        {
            "title": "极限的定义",
            "minutes": 4,
            "blocks": [
                {
                    "type": "text",
                    "heading": "概念",
                    "paragraphs": [
                        "当 x 趋近于 a 时，如果 f(x) 无限趋近于一个确定的数 A，那么就称 A 是函数在 x 趋近于 a 时的极限。"
                    ],
                },
                {
                    "type": "knowledge",
                    "heading": "核心知识点",
                    "items": [
                        {
                            "title": "极限的定义",
                            "paragraphs": ["条件：x 趋近于 a；对象：函数 f(x)；结论：无限趋近的那个确定数 A 就是极限。"],
                            "bullets": ["x 趋近于 a", "f(x) 无限趋近于 A", "A 是确定的数"],
                        }
                    ],
                },
            ],
        },
        {
            "title": "重要极限与课堂例题",
            "minutes": 3,
            "blocks": [
                {
                    "type": "formula",
                    "heading": "重要极限公式",
                    "items": [{"name": "重要极限一", "display": "\\lim_{x \\to 0} \\frac{\\sin(x)}{x} = 1"}],
                },
                {
                    "type": "example",
                    "heading": "课堂例题",
                    "items": [
                        {
                            "title": "求 sin(x)/x 的极限",
                            "topic": "重要极限",
                            "problem": "求当 x 趋近于 0 时，sin(x)/x 的极限。",
                            "steps": ["识别为课堂给出的重要极限形式", "直接应用公式得到结果"],
                            "answer": "1",
                        }
                    ],
                },
            ],
        },
    ],
    "keyTakeaways": ["极限刻画的是趋近趋势，不是取到该点", "课堂给出的重要极限：x→0 时 sin(x)/x → 1"],
    "homework": [],
}


def test_short_lecture_faithful_note_is_accepted(make_client, stub) -> None:
    """146 字的短时讲解：忠实笔记必须过审（问题 B 的接口级回归）。"""
    stub.queue_draft(FAITHFUL_SHORT_DRAFT)
    client = make_client()
    response = client.post("/api/v1/notes/generate", json=SHORT_GAOSHU_BODY)
    assert response.status_code == 200, response.text
    note = response.json()
    assert note["courseName"] == "高等数学" and note["classQuestions"] == []
    assert len(stub.calls) == 1  # 一次就过，不需要逼模型返工凑字数
    # 提示词里必须带上这段短转录本身，且带上了「不要编造」的同源长度说明
    prompt = stub.bodies[0]["messages"][1]["content"]
    assert "sin(x)/x 的极限" in prompt and "不编造" in prompt


def test_short_lecture_still_rejects_content_that_is_too_thin(make_client, stub) -> None:
    """下限收敛不等于没有下限：短课里只写两句话同样被拒。"""
    thin_draft = {
        "title": "极限",
        "summary": "讲了极限。",
        "keywords": ["极限", "趋近"],
        "chapters": [{"title": "极限", "blocks": [{"type": "list", "items": ["极限定义"]}]}],
        "keyTakeaways": ["极限"],
    }
    # 两次都只交两句话：修复重试也救不回来，必须报错而不是放行
    stub.queue_draft(thin_draft)
    stub.queue_draft(thin_draft)
    client = make_client()
    response = client.post("/api/v1/notes/generate", json=SHORT_GAOSHU_BODY)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "note_quality_rejected"
