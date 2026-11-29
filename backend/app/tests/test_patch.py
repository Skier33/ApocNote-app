"""PATCH /api/v1/notes/{id}：保存用户编辑。"""

from __future__ import annotations

import json
import time
from typing import Any

from fastapi.testclient import TestClient


def test_patch_scalar_fields(client: TestClient, generated_note: dict[str, Any]) -> None:
    time.sleep(0.01)
    response = client.patch(
        f"/api/v1/notes/{generated_note['id']}",
        json={"title": "动量守恒定律（订正版）", "keywords": ["动量守恒", "矢量性"], "homework": None},
    )
    assert response.status_code == 200, response.text
    note = response.json()
    assert note["title"] == "动量守恒定律（订正版）"
    assert note["keywords"] == ["动量守恒", "矢量性"]
    # 置空后该键整体消失，而不是返回 null —— 前端类型是 homework?: string[]，
    # null 不在它的类型范围内（见 test_contract.py 的响应体结构校验）
    assert "homework" not in note
    assert note["updatedAt"] > generated_note["updatedAt"]
    assert note["createdAt"] == generated_note["createdAt"]
    # 没提交的字段保持不变
    assert note["summary"] == generated_note["summary"]
    assert note["chapters"] == generated_note["chapters"]
    # 已落库
    assert client.get(f"/api/v1/notes/{generated_note['id']}").json() == note


def test_patch_chapters_keeps_contract_and_ids(client: TestClient, generated_note: dict[str, Any]) -> None:
    chapters = [dict(c, id="") for c in generated_note["chapters"]]
    chapters[1]["blocks"][2]["items"][0]["answer"] = "碰后共同速度为 0，两物体静止。"
    response = client.patch(f"/api/v1/notes/{generated_note['id']}", json={"chapters": chapters})
    assert response.status_code == 200, response.text
    note = response.json()
    assert note["chapters"][1]["blocks"][2]["items"][0]["answer"] == "碰后共同速度为 0，两物体静止。"
    ids = [c["id"] for c in note["chapters"]] + [b["id"] for c in note["chapters"] for b in c["blocks"]]
    assert all(ids) and len(ids) == len(set(ids))


def test_patch_rejects_empty_body(client: TestClient, generated_note: dict[str, Any]) -> None:
    response = client.patch(f"/api/v1/notes/{generated_note['id']}", json={})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_patch_rejects_bad_enum(client: TestClient, generated_note: dict[str, Any]) -> None:
    response = client.patch(f"/api/v1/notes/{generated_note['id']}", json={"style": "cute"})
    assert response.status_code == 422


def test_patch_rejects_example_without_answer(client: TestClient, generated_note: dict[str, Any]) -> None:
    bad = [
        {
            "title": "坏章节",
            "blocks": [
                {
                    "type": "example",
                    "items": [{"title": "无答案例题", "topic": "t", "problem": "p", "steps": ["s"], "answer": ""}],
                }
            ],
        }
    ]
    response = client.patch(f"/api/v1/notes/{generated_note['id']}", json={"chapters": bad})
    assert response.status_code == 422
    assert "答案" in json.dumps(response.json(), ensure_ascii=False) or "answer" in response.text
