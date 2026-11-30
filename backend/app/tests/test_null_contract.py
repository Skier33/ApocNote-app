"""null / undefined 契约（补充修复任务 3）。

前端 src/types/index.ts 里 `field?: T` 与 `field: string | null` 是两回事：
前者只接受「缺省」，后者必须保留 null。这里把每一个可选字段都钉成可执行的断言，
并且守住「不得使用无差别 exclude_none」这条线——空字符串、空数组、False 都是有效数据。
"""

from __future__ import annotations

import json
from typing import Any, Union, get_args, get_origin

from app.models.schemas import (
    CalloutBlock,
    ClassNote,
    ClassQuestion,
    ExampleBlock,
    Formula,
    FormulaBlock,
    JobView,
    KnowledgeBlock,
    KnowledgeItem,
    ListBlock,
    NoteChapter,
    Pitfall,
    PitfallBlock,
    SolvedExample,
    TableBlock,
    TextBlock,
    TranscriptSegment,
    UploadedFileMeta,
)
from app.services.contract import NULLABLE_BY_CONTRACT, TS_OPTIONAL_FIELDS, drop_optional_nulls

# 出现在 ClassNote / JobView 响应里的全部模型
# （/health 是诊断接口，前端没有对应类型，不在这次 null 策略范围内）
RESPONSE_MODELS = (
    ClassNote,
    NoteChapter,
    TextBlock,
    KnowledgeBlock,
    FormulaBlock,
    ExampleBlock,
    PitfallBlock,
    ListBlock,
    TableBlock,
    CalloutBlock,
    KnowledgeItem,
    Formula,
    SolvedExample,
    Pitfall,
    ClassQuestion,
    TranscriptSegment,
    UploadedFileMeta,
    JobView,
)


def _is_optional_field(field: Any) -> bool:
    """Pydantic 里「可以为 null 且默认 None」的字段，才需要登记 null 策略。"""
    if field.default is not None or field.default_factory is not None:
        return False
    return get_origin(field.annotation) is Union and type(None) in get_args(field.annotation)


def test_every_optional_field_in_the_note_contract_is_listed() -> None:
    """新增可选字段却忘了登记名单 → 这条先红，避免线上又冒出 null。"""
    missing: dict[str, list[str]] = {}
    for model in RESPONSE_MODELS:
        offenders = [
            (field.alias or name)
            for name, field in model.model_fields.items()
            if _is_optional_field(field) and (field.alias or name) not in TS_OPTIONAL_FIELDS | NULLABLE_BY_CONTRACT
        ]
        if offenders:
            missing[model.__name__] = offenders
    assert not missing, f"这些可选字段未登记 null 策略：{missing}"


# ------------------------------------------------------------------ 逐字段行为

FULL_NOTE_WITH_NULLS: dict[str, Any] = {
    "id": "note_nulls",
    "title": "函数的极限",
    "courseId": "course-1",
    "courseName": "高等数学",
    "chapterLabel": "函数的极限",
    "lessonDate": "2026-11-24",
    "style": "standard",
    "mode": "detailed",
    "summary": "极限定义与重要极限",
    "keywords": ["极限", "重要极限"],
    "teacher": "",  # 空字符串是有效数据，不能被当成「没有」删掉
    "audioDuration": 63,
    "keyTakeaways": ["x→0 时 sin x / x = 1"],
    "createdAt": 1,
    "updatedAt": 2,
    "homework": None,
    "source": None,
    "transcript": None,
    "chapters": [
        {
            "id": "ch-1",
            "title": "极限的定义",
            "minutes": None,
            "blocks": [
                {
                    "id": "b-1",
                    "type": "text",
                    "heading": None,
                    "detailOnly": None,
                    "paragraphs": ["当 x 趋近 a 时 f(x) 无限趋近确定的数 A。"],
                },
                {
                    "id": "b-2",
                    "type": "knowledge",
                    "heading": None,
                    "detailOnly": None,
                    "items": [
                        {
                            "id": "k-1",
                            "title": "极限",
                            "paragraphs": ["记作 lim f(x) = A。"],
                            "bullets": None,
                            "formulaRefs": None,
                            "detailOnly": None,
                        }
                    ],
                },
                {
                    "id": "b-3",
                    "type": "formula",
                    "heading": None,
                    "items": [{"id": "f-1", "name": "重要极限", "display": "\\lim_{x\\to 0}\\frac{\\sin x}{x}=1", "note": None}],
                },
                {
                    "id": "b-4",
                    "type": "example",
                    "heading": None,
                    "items": [
                        {
                            "id": "e-1",
                            "title": "求极限",
                            "topic": "重要极限",
                            "problem": "求 lim sin x / x。",
                            "steps": ["代入重要极限公式"],
                            "answer": "1",
                            "hint": None,
                            "variation": None,
                        }
                    ],
                },
                {
                    "id": "b-5",
                    "type": "pitfall",
                    "heading": None,
                    "items": [
                        {
                            "id": "p-1",
                            "title": "忽略取值范围",
                            "wrong": "直接代入 x=0",
                            "right": "先看是否 0/0 型",
                            "reason": "函数在 0 处无定义",
                        }
                    ],
                },
                {
                    "id": "b-6",
                    "type": "list",
                    "heading": None,
                    "ordered": False,
                    "detailOnly": None,
                    "items": ["定义", "重要极限"],
                },
                {
                    "id": "b-7",
                    "type": "table",
                    "heading": None,
                    "caption": None,
                    "detailOnly": None,
                    "columns": ["x", "f(x)"],
                    "rows": [["0.1", "0.998"]],
                },
            ],
        }
    ],
    "classQuestions": [
        {
            "question_id": "q-1",
            "question_type": "计算题",
            "question_source": "课堂例题",
            "question_content": "求 lim sin x / x",
            "options": [],
            "answer": None,  # 课堂上没给答案 → 必须保留 null
            "solution": None,
            "source_time": "00:00:41",
            "source_start": 41,
            "confidence": "high",
            "needs_review": False,
            "evidence": "接下来讲一个重要例子",
            "repeated_at": None,
            "review_reason": None,
        }
    ],
}


def test_all_ts_optional_fields_are_omitted_not_null() -> None:
    payload = drop_optional_nulls(json.loads(json.dumps(FULL_NOTE_WITH_NULLS)))
    chapter = payload["chapters"][0]
    assert "minutes" not in chapter

    blocks = chapter["blocks"]
    for key in ("heading", "detailOnly", "caption"):
        assert all(key not in block for block in blocks), key
    # 有效数据一个都不能少
    assert blocks[0]["paragraphs"] and blocks[5]["items"] and blocks[6]["rows"]
    assert blocks[5]["ordered"] is False  # False 不是 null，不能被删
    assert payload["teacher"] == ""
    assert payload["classQuestions"][0]["options"] == []

    assert "bullets" not in blocks[1]["items"][0]
    assert "formulaRefs" not in blocks[1]["items"][0]
    assert "detailOnly" not in blocks[1]["items"][0]
    assert "note" not in blocks[2]["items"][0]
    assert "hint" not in blocks[3]["items"][0]
    assert "variation" not in blocks[3]["items"][0]
    for key in ("homework", "source", "transcript"):
        assert key not in payload, key

    question = payload["classQuestions"][0]
    assert "repeated_at" not in question and "review_reason" not in question


def test_contract_null_fields_are_kept() -> None:
    """ClassQuestion.answer / solution 的 null 是「课堂上没给出」的证据，不许省略。"""
    payload = drop_optional_nulls(json.loads(json.dumps(FULL_NOTE_WITH_NULLS)))
    question = payload["classQuestions"][0]
    assert "answer" in question and question["answer"] is None
    assert "solution" in question and question["solution"] is None


def test_null_and_missing_mean_the_same_for_optional_but_differ_on_the_wire() -> None:
    """前端两种写法都能读到 undefined，但响应体里只允许出现「缺省」那一种。"""
    missing = {k: v for k, v in FULL_NOTE_WITH_NULLS.items() if k != "homework"}
    with_null = dict(FULL_NOTE_WITH_NULLS, homework=None)
    assert drop_optional_nulls(missing) == drop_optional_nulls(with_null)
    assert "homework" not in drop_optional_nulls(with_null)


def test_drop_is_recursive_through_lists_and_dicts() -> None:
    messy = {"chapters": [{"blocks": [{"items": [{"note": None, "name": "公式"}], "heading": None}]}]}
    out = drop_optional_nulls(messy)
    assert out["chapters"][0]["blocks"][0]["items"] == [{"name": "公式"}]
    assert "heading" not in out["chapters"][0]["blocks"][0]


def test_unknown_null_is_kept_and_visible() -> None:
    """名单外的 null 不能被静默吞掉——那会让排查变成黑洞。"""
    out = drop_optional_nulls({"title": None})
    assert out == {"title": None}


# ------------------------------------------------------------------ 接口层表现

# 146 字短课（与验收用的同一段高等数学转录），只带必填字段，可选字段一律不给值
SHORT_BODY: dict[str, Any] = {
    "courseName": "高等数学",
    "chapterLabel": "函数的极限",
    "style": "standard",
    "mode": "detailed",
    "file": {"name": "高数第1讲.mp3", "size": 4213567, "type": "audio/mpeg", "kind": "audio", "duration": 63},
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

# 只依据上面这段短课、不给任何可选字段的最小可信笔记
MINIMAL_DRAFT: dict[str, Any] = {
    "title": "函数的极限",
    "summary": (
        "本节课学习函数极限的定义：当 x 趋近于 a 时，若 f(x) 无限趋近于确定的数 A，则称 A 是函数在 x 趋近于 a 时的极限；"
        "随后用重要极限求出 x 趋近于 0 时 sin(x)/x 的极限等于 1。"
    ),
    "keywords": ["函数的极限", "重要极限"],
    "chapters": [
        {
            "title": "极限的定义",
            "blocks": [
                {
                    "type": "knowledge",
                    "items": [
                        {
                            "title": "极限的定义",
                            "paragraphs": [
                                "当 x 趋近于 a 时，如果函数 f(x) 无限趋近于一个确定的数 A，那么就称 A 是函数在 x 趋近于 a 时的极限。",
                                "定义里两个对象要分清：自变量的趋近过程 x→a，以及函数值趋近的对象 A。",
                            ],
                        }
                    ],
                },
                {
                    "type": "formula",
                    "items": [
                        {"id": "f-limit", "name": "重要极限", "display": "\\lim_{x\\to 0}\\frac{\\sin x}{x}=1"},
                    ],
                },
            ],
        },
        {
            "title": "重要极限的应用",
            "blocks": [
                {
                    "type": "list",
                    "ordered": False,
                    "items": ["确认是 x→0 的形式", "直接套用重要极限公式", "得到极限值 1"],
                },
                {
                    "type": "example",
                    "items": [
                        {
                            "id": "e-limit",
                            "title": "求 sin(x)/x 的极限",
                            "topic": "重要极限",
                            "problem": "求当 x 趋近于 0 时 sin(x)/x 的极限。",
                            "steps": ["这是 x→0 时的 0/0 形式", "套用课堂给出的重要极限公式"],
                            "answer": "极限等于 1。",
                        }
                    ],
                },
            ],
        },
    ],
    "keyTakeaways": [
        "极限描述的是函数值随 x 趋近而逼近的确定数，不是函数在该点的取值。",
        "x 趋近于 0 时 sin(x)/x 的极限等于 1，这是课堂给出的重要极限。",
    ],
}


def test_http_response_main_fields_and_class_question_nulls(make_client, stub) -> None:
    stub.queue_draft(MINIMAL_DRAFT)
    client = make_client()
    response = client.post("/api/v1/notes/generate", json=SHORT_BODY)
    assert response.status_code == 200, response.text
    payload = response.json()

    # ClassNote 主要字段必须照常返回，修 null 不能把数据修没
    for key in (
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
    ):
        assert key in payload, f"主字段 {key} 丢失"
    assert payload["classQuestions"] == []  # 空数组 ≠ 缺省：第二阶段约定返回 []
    assert payload["transcript"], "转录片段要保留，供题目识别与回听定位使用"
    assert payload["source"]["name"] == SHORT_BODY["file"]["name"]

    blocks = payload["chapters"][0]["blocks"]
    assert "minutes" not in payload["chapters"][0]
    assert "heading" not in blocks[0] and "detailOnly" not in blocks[0]
    assert "bullets" not in blocks[0]["items"][0] and "formulaRefs" not in blocks[0]["items"][0]
    assert "note" not in blocks[1]["items"][0]  # Formula.note 没给 → 省略
    assert "homework" not in payload
    # 重新入库再读出，null 策略必须稳定（不能一次省略、一次给 null）
    again = client.get(f"/api/v1/notes/{payload['id']}").json()
    assert again == payload


def test_job_view_omits_optional_nulls(make_client) -> None:
    client = make_client(dashscope_api_key="")
    response = client.post("/api/v1/notes/generate", json=SHORT_BODY)
    assert response.status_code == 503
    job = client.get(f"/api/v1/jobs/{response.headers['X-ApocNote-Job-Id']}").json()
    assert job["status"] == "error"
    assert job["error"]  # 有值的字段照常返回
    assert "noteId" not in job, "没有笔记时 noteId 应省略，而不是返回 null"

