"""数据契约单测：camelCase / snake_case 规则、必填结构、id 补齐、密度规则。"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.models.schemas import (
    CalloutBlock,
    ClassNote,
    ClassQuestion,
    ExampleBlock,
    Formula,
    GenerateNoteRequest,
    KnowledgeItem,
    NoteChapter,
    NoteDraft,
    SolvedExample,
    TableBlock,
    to_camel,
)
from app.prompts.note_prompt import build_messages, source_length
from app.services.note_service import note_to_payload, stable_course_id
from app.services.quality import check_density, density_floor, hydrate_ids, note_char_count


def test_to_camel() -> None:
    assert to_camel("lesson_date") == "lessonDate"
    assert to_camel("audio_duration") == "audioDuration"
    assert to_camel("id") == "id"
    assert to_camel("key_takeaways") == "keyTakeaways"


def test_class_note_serializes_camel_and_class_question_stays_snake() -> None:
    note = ClassNote.model_validate(
        {
            "id": "note_1",
            "title": "t",
            "summary": "摘要内容",
            "keywords": ["k"],
            "chapters": [{"id": "ch_1", "title": "c", "blocks": [{"id": "b_1", "type": "list", "items": ["x"]}]}],
            "keyTakeaways": ["a"],
            "classQuestions": [
                {
                    "question_id": "q_1",
                    "question_type": "填空题",
                    "question_source": "课堂练习",
                    "question_content": "动量的定义式是 ____。",
                    "answer": None,
                    "solution": None,
                    "source_time": "00:01:20",
                    "source_start": 80,
                    "confidence": "high",
                    "needs_review": False,
                    "evidence": "老师：填一下动量定义",
                }
            ],
        }
    )
    dumped = note.model_dump(mode="json", by_alias=True)
    assert "keyTakeaways" in dumped and "createdAt" in dumped
    q = dumped["classQuestions"][0]
    assert q["question_id"] == "q_1" and q["needs_review"] is False
    assert "questionId" not in q
    # 铁律：answer 为 null 时必须原样保留，不能被 camel 化过程吃掉
    assert q["answer"] is None and q["solution"] is None


def test_class_question_rejects_bad_source_time() -> None:
    with pytest.raises(ValidationError, match="HH:MM:SS"):
        ClassQuestion.model_validate(
            {
                "question_id": "q",
                "question_type": "选择题",
                "question_source": "课堂例题",
                "question_content": "c",
                "source_time": "1:20",
            }
        )


def test_example_requires_steps_and_answer() -> None:
    with pytest.raises(ValidationError, match="答案"):
        SolvedExample.model_validate({"title": "t", "problem": "p", "steps": ["s"], "answer": ""})
    with pytest.raises(ValidationError, match="步骤"):
        SolvedExample.model_validate({"title": "t", "problem": "p", "steps": ["  "], "answer": "a"})


def test_table_rows_must_match_columns() -> None:
    with pytest.raises(ValidationError, match="列数"):
        TableBlock.model_validate({"columns": ["a", "b"], "rows": [["1"], ["1", "2"]]})


def test_callout_requires_heading_and_content() -> None:
    with pytest.raises(ValidationError):
        CalloutBlock.model_validate({"tone": "tip", "heading": "", "content": "x"})


def test_knowledge_item_needs_paragraphs() -> None:
    with pytest.raises(ValidationError, match="正文"):
        KnowledgeItem.model_validate({"title": "只有标题"})


def test_formula_display_cannot_be_blank() -> None:
    with pytest.raises(ValidationError):
        Formula.model_validate({"name": "n", "display": "   "})


def test_chapter_requires_blocks() -> None:
    with pytest.raises(ValidationError, match="内容块"):
        NoteChapter.model_validate({"title": "空章节", "blocks": []})


def test_example_block_items_are_typed() -> None:
    block = ExampleBlock.model_validate({"items": [{"title": "t", "problem": "p", "steps": ["s"], "answer": "a"}]})
    assert isinstance(block.items[0], SolvedExample)


def test_draft_requires_keywords_and_takeaways() -> None:
    with pytest.raises(ValidationError, match="关键词"):
        NoteDraft.model_validate(
            {
                "title": "t",
                "summary": "摘要",
                "keywords": [],
                "chapters": [{"title": "c", "blocks": [{"type": "list", "items": ["x"]}]}],
                "keyTakeaways": ["a"],
            }
        )


def test_generate_request_accepts_camel_and_snake() -> None:
    base = {
        "courseName": "高等数学",
        "style": "standard",
        "mode": "concise",
        "transcript": {"text": "今天讲导数", "duration": 60, "segments": []},
    }
    assert GenerateNoteRequest.model_validate(base).course_name == "高等数学"
    snake = {
        "course_name": "高等数学",
        "chapter_label": "导数",
        "style": "standard",
        "mode": "concise",
        "transcript": {"text": "今天讲导数"},
    }
    assert GenerateNoteRequest.model_validate(snake).chapter_label == "导数"


def test_empty_transcript_is_rejected() -> None:
    with pytest.raises(ValidationError, match="转录"):
        GenerateNoteRequest.model_validate(
            {
                "courseName": "高等数学",
                "style": "standard",
                "mode": "concise",
                "transcript": {"text": "   ", "segments": [{"start": 0, "end": 1, "text": ""}]},
            }
        )


def test_note_style_enum_is_closed() -> None:
    with pytest.raises(ValidationError):
        GenerateNoteRequest.model_validate(
            {
                "courseName": "c",
                "style": "cute",
                "mode": "detailed",
                "transcript": {"text": "x"},
            }
        )


def test_hydrate_ids_fills_and_dedupes() -> None:
    note = ClassNote.model_validate(
        {
            "id": "note_1",
            "title": "t",
            "summary": "s",
            "keywords": ["k"],
            "keyTakeaways": ["a"],
            "chapters": [
                {
                    "id": "ch_1",
                    "title": "c1",
                    "blocks": [
                        {"id": "ch_1", "type": "list", "items": ["x"]},  # 与章节 id 冲突，应被重写
                        {"type": "formula", "items": [{"name": "n", "display": "a=b", "id": "f-keep"}]},
                    ],
                }
            ],
        }
    )
    hydrate_ids(note)
    chapter, (block_a, block_b) = [(c, c.blocks) for c in note.chapters][0]
    assert chapter.id == "ch_1"
    assert block_a.id and block_a.id != "ch_1"
    assert block_b.items[0].id == "f-keep"  # 已有 id 保留，便于 formulaRefs 指得上


def test_hydrate_drops_dangling_formula_refs() -> None:
    note = ClassNote.model_validate(
        {
            "id": "n",
            "title": "t",
            "summary": "s",
            "keywords": ["k"],
            "keyTakeaways": ["a"],
            "chapters": [
                {
                    "title": "c",
                    "blocks": [
                        {"type": "knowledge", "items": [{"title": "k", "paragraphs": ["p"], "formulaRefs": ["ghost"]}]},
                        {"type": "formula", "items": [{"name": "f", "display": "x=y", "id": "f-real"}]},
                    ],
                }
            ],
        }
    )
    hydrate_ids(note)
    knowledge = note.chapters[0].blocks[0].items[0]
    assert knowledge.formula_refs is None


def test_density_rules() -> None:
    thin = NoteDraft.model_validate(
        {
            "title": "t",
            "summary": "太短",
            "keywords": ["a", "b"],
            "chapters": [
                {"title": "c1", "blocks": [{"type": "list", "items": ["x"]}]},
                {"title": "c2", "blocks": [{"type": "list", "items": ["y"]}]},
            ],
            "keyTakeaways": ["k"],
        }
    )
    with pytest.raises(Exception, match="正文过少"):
        check_density("detailed", thin.chapters, thin.summary, thin.key_takeaways)
    with pytest.raises(Exception, match="章节"):
        check_density("detailed", [], "x" * 600, ["y"])
    with pytest.raises(Exception, match="过长"):
        check_density("concise", thin.chapters, "z" * 1600, ["k"])


def test_char_count_counts_block_content() -> None:
    block = CalloutBlock.model_validate({"tone": "note", "heading": "注意", "content": "先规定正方向"})
    assert note_char_count([NoteChapter.model_validate({"title": "c", "blocks": [block]})]) >= 9


# -------------------------------------------------- 短时课堂文本（验收问题 B）

SHORT_SOURCE = 186  # 验收用那段 146 字高数转录渲染后的大致长度


def test_density_floor_is_unchanged_for_a_real_lecture() -> None:
    """正常长度的一节课仍然要求 500 字 / 2 章节，标准没有被降低。"""
    assert density_floor("detailed", 0) == (500, 2)
    assert density_floor("detailed", 1658) == (500, 2)
    assert density_floor("concise", 1658) == (150, 1)


def test_density_floor_scales_down_only_for_short_transcripts() -> None:
    """短时讲解：下限收敛到「转录字数 × 0.6」与绝对底线里较大的那个。"""
    assert density_floor("detailed", SHORT_SOURCE) == (120, 1)  # 186*0.6=111 < 绝对底线 120
    assert density_floor("concise", SHORT_SOURCE) == (111, 1)  # 186*0.6=111 > 绝对底线 60
    assert density_floor("concise", 4000) == (150, 1)  # 长课回到模式基准


def test_faithful_note_for_short_lecture_passes_quality_check() -> None:
    """只依据 146 字课堂文本、不含任何编造内容的笔记，必须能通过 detailed 校验。

    修问题 B 之前：这里会被「正文过少（380 字，要求 ≥500 字）」拒掉，
    等于逼模型为了过审去编造课堂没讲的内容。
    """
    chapters = [
        NoteChapter.model_validate(
            {
                "title": "极限的定义",
                "blocks": [
                    {
                        "type": "text",
                        "heading": "概念",
                        "paragraphs": [
                            "当 x 趋近于 a 时，若 f(x) 无限趋近于确定的数 A，"
                            "则称 A 是函数在 x 趋近于 a 时的极限。"
                        ],
                    },
                    {
                        "type": "knowledge",
                        "heading": "核心知识点",
                        "items": [
                            {
                                "title": "极限的定义",
                                "paragraphs": ["条件：x 趋近于 a；对象：f(x)；结论：A 是极限。"],
                                "bullets": ["x 趋近于 a", "f(x) 无限趋近于 A", "A 是确定的数"],
                            }
                        ],
                    },
                ],
            }
        ),
        NoteChapter.model_validate(
            {
                "title": "重要极限与课堂例题",
                "blocks": [
                    {
                        "type": "formula",
                        "heading": "重要极限公式",
                        "items": [
                            {"name": "重要极限一", "display": "\\lim_{x \\to 0} \\frac{\\sin(x)}{x} = 1"}
                        ],
                    },
                    {
                        "type": "example",
                        "heading": "课堂例题",
                        "items": [
                            {
                                "title": "求 sin(x)/x 的极限",
                                "topic": "重要极限",
                                "problem": "求当 x 趋近于 0 时，sin(x)/x 的极限。",
                                "steps": ["识别为课堂给出的重要极限形式", "直接应用公式"],
                                "answer": "1",
                            }
                        ],
                    },
                ],
            }
        ),
    ]
    summary = "本节课学习函数极限的定义，并用重要极限求 sin(x)/x 在 x→0 时的极限。"
    takeaways = ["极限刻画的是趋近趋势", "重要极限：x→0 时 sin(x)/x → 1"]
    chars = check_density("detailed", chapters, summary, takeaways, SHORT_SOURCE)
    assert chars >= 120
    # 同一份笔记在长课场景下仍不达标（下限回到 500）
    with pytest.raises(Exception, match="正文过少"):
        check_density("detailed", chapters, summary, takeaways, 20000)


def test_prompt_states_the_same_numbers_the_validator_enforces() -> None:
    """提示词里的长度要求必须和后端校验同源，否则模型会被字数目标诱导编造。"""
    req = GenerateNoteRequest.model_validate(
        {
            "courseName": "高等数学",
            "style": "standard",
            "mode": "detailed",
            "transcript": {
                "text": "今天我们学习函数的极限。",
                "duration": 60,
                "segments": [{"start": 0, "end": 8, "speaker": "教师", "text": "今天我们学习函数的极限。"}],
            },
        }
    )
    source_chars = source_length(req, 24000)
    user_prompt = build_messages(req, 24000)[1]["content"]
    min_chars, min_chapters = density_floor("detailed", source_chars)
    assert f"正文不少于 {min_chars} 字" in user_prompt
    assert "不编造" in user_prompt
    assert "不少于 600 字" not in user_prompt


def test_course_id_is_stable_across_generations() -> None:
    """前端不传 courseId 时（useGeneration 就是没传），同名课程要聚到同一门课。"""
    assert stable_course_id("高等数学") == stable_course_id(" 高等数学 ")
    assert stable_course_id("高等数学") != stable_course_id("线性代数")
    assert stable_course_id("高等数学").startswith("course-")


def test_payload_keeps_class_question_nulls_but_drops_optional_ones() -> None:
    """ClassQuestion.answer / solution 的 null 是第一阶段定的硬契约，必须原样保留；
    其余 TS 可选字段的 null 一律去掉。"""
    note = ClassNote.model_validate(
        {
            "id": "note_x",
            "title": "t",
            "courseName": "高等数学",
            "lessonDate": "2026-11-24",
            "summary": "摘要",
            "keywords": ["极限"],
            "chapters": [
                {
                    "id": "ch1",
                    "title": "c",
                    "blocks": [
                        {"id": "b1", "type": "list", "items": ["x"], "heading": None, "detailOnly": None}
                    ],
                }
            ],
            "keyTakeaways": ["k"],
            "classQuestions": [
                {
                    "question_id": "q1",
                    "question_type": "简答题",
                    "question_source": "课堂提问",
                    "question_content": "火箭在真空中加速靠的是什么？",
                    "options": [],
                    "answer": None,
                    "solution": None,
                    "source_time": "00:01:00",
                    "source_start": 60,
                    "confidence": "medium",
                    "needs_review": False,
                    "evidence": "下节课提问",
                }
            ],
        }
    )
    payload = note_to_payload(note)
    assert "heading" not in payload["chapters"][0]["blocks"][0]
    assert "detailOnly" not in payload["chapters"][0]["blocks"][0]
    question = payload["classQuestions"][0]
    assert question["answer"] is None and question["solution"] is None
    assert question["question_content"] == "火箭在真空中加速靠的是什么？"
