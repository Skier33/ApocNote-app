"""Qwen 笔记生成提示词。

设计原则：
- 内容唯一来源是转录原文，缺信息就少写，绝不允许编造；
- 输出必须是单个 JSON 对象（配合 response_format=json_object），键名用 camelCase，
  与后端 NoteDraft 校验模型一致；id / 时间戳 / 课程字段由后端补齐，模型不要自造；
- style 控制行文气质，mode 控制信息密度，两者都必须真的体现在输出里。
"""

from __future__ import annotations

import json
from typing import Any

from ..models.schemas import GenerateNoteRequest, NoteMode
from ..services.quality import SHORT_SOURCE_CHARS, density_floor

# 前端 src/utils/math.tsx 只支持这些受限记法，超出的会原样显示成文本
FORMULA_SYNTAX = "^{...} 上标、_{...} 下标、\\frac{a}{b} 分数、\\sqrt{x} 根号、\\times \\cdot \\approx"

DRAFT_SCHEMA: dict[str, Any] = {
    "title": "本节标题（≤20 字）",
    "teacher": "授课老师，转录里没提到就留空字符串",
    "summary": "课堂摘要，120-200 字，一段话讲清这节课讲了什么、结论是什么",
    "keywords": ["关键词1", "关键词2", "……（5-8 个，取自课堂用词）"],
    "chapters": [
        {
            "title": "章节标题",
            "minutes": "该节大致讲解分钟数（整数，没把握就省略此字段）",
            "blocks": [
                {"type": "text", "heading": "可选小标题", "paragraphs": ["正文段落"], "detailOnly": "可选布尔"},
                {
                    "type": "knowledge",
                    "heading": "知识点",
                    "items": [
                        {
                            "title": "知识点名称",
                            "paragraphs": ["定义/结论正文，一段一条"],
                            "bullets": ["可选要点"],
                            "formulaRefs": ["可选：引用同一笔记里 formula 的 id"],
                            "detailOnly": "可选布尔，true 表示只在详细笔记出现"
                        }
                    ],
                },
                {
                    "type": "formula",
                    "heading": "核心公式",
                    "items": [{"name": "公式名称", "display": "受限 LaTeX 文本", "note": "使用条件/变量含义"}],
                },
                {
                    "type": "example",
                    "heading": "课堂例题",
                    "items": [
                        {
                            "title": "例题名称",
                            "topic": "考点",
                            "problem": "题干（保留老师给的数据）",
                            "steps": ["第一步", "第二步"],
                            "answer": "课堂上给出的最终答案",
                            "hint": "可选：思路点拨",
                            "variation": "可选：变式练习"
                        }
                    ],
                },
                {
                    "type": "pitfall",
                    "heading": "易错点",
                    "items": [{"title": "易错点", "wrong": "常见错误做法", "right": "正确做法", "reason": "为什么"}],
                },
                {"type": "list", "heading": "可选", "ordered": "布尔", "items": ["条目"]},
                {"type": "table", "heading": "可选", "columns": ["列1", "列2"], "rows": [["单元格", "单元格"]], "caption": "可选"},
                {"type": "callout", "tone": "tip|warn|note", "heading": "提示标题", "content": "提示内容"},
            ],
        }
    ],
    "keyTakeaways": ["本节总结，3-6 条，一条一个结论"],
    "homework": ["课堂上明确布置的作业；没有就给空数组 []"],
}

_SCHEMA_TEXT = json.dumps(DRAFT_SCHEMA, ensure_ascii=False, indent=2)

SYSTEM_PROMPT = (
    """你是「ApocNote（启示录-课迹）」的课堂笔记整理引擎，输入是一段中文课堂转录文本（带时间戳），
输出是一份结构化课堂笔记。你必须只输出一个 JSON 对象，不要输出 Markdown 代码块、不要任何解释文字。

【铁律】
1. 一切内容只能来自转录原文。转录里没说的定义、公式、数据、结论、答案、作业，一律不得补充、不得推测、不得用常识填充。
2. 宁可少写，不可编造。某类内容（如公式、例题、易错点）课堂上确实没有，就不要输出该类型的 block，也不要写占位文字。
3. 例题必须同时有题干、至少 1 条解题步骤、以及课堂上明确给出的答案；没有给出答案的题整题不要收录。
4. 公式要保持原意：变量、上下标、系数、单位都不能改写；用受限记法书写（"""
    + FORMULA_SYNTAX
    + """），不要写 \\begin{equation} 这类环境。
5. 不要输出 id 字段（后端统一分配），也不要输出 classQuestions、createdAt、updatedAt 这些后端字段。
6. 老师口误或自我纠正时，以老师最终确认的表述为准。
7. 全部使用简体中文，术语与老师课上用词一致。

【输出 JSON 结构】（键名用 camelCase，字段含义见注释，注释文字不要出现在输出里）
"""
    + _SCHEMA_TEXT
    + """

【block 类型只能用这 8 种】text / knowledge / formula / example / pitfall / list / table / callout。
每个 block 必须有 type 和该类型要求的字段；callout 的 heading、content 必填。"""
)

STYLE_GUIDE: dict[str, str] = {
    "standard": "行文平实、条理清楚，像一份标准课程笔记：先结论后解释，句子短，少用修辞。",
    "elegant": "行文雅致、措辞讲究，句子更连贯顺滑，段落之间有承接，但信息量不打折、不堆砌空话。",
    "book": "教材化的书面语：定义、定理、条件、结论层次严谨，术语完整，必要时补全符号说明，语气客观。",
    "lively": "轻松口语化的课堂笔记，贴近老师讲课的语气，可用「我们」「注意这里」这类表达，但仍要有干货、不插科打诨。",
}

MODE_GUIDE: dict[str, str] = {
    "detailed": (
        "详细笔记：每章 3-5 个 block，按讲课顺序完整覆盖；"
        "知识点正文要写清定义、条件、推导思路与适用场景；"
        "老师随口补充的解释、边界讨论、举例说明都要留下；"
        "对只有详细笔记才需要的内容标记 detailOnly=true。"
    ),
    "concise": (
        "简洁笔记：每章 2-3 个 block，只保留骨架；"
        "每个知识点正文压缩到 1 段 1-2 句，不写推导过程与补充讨论；"
        "不要使用 detailOnly；关键词、核心公式、易错点、本节总结仍必须保留；"
        "必须明显比详细笔记更短、信息密度更低。"
    ),
}


def source_length(req: GenerateNoteRequest, max_chars: int) -> int:
    """本次真正喂给模型的转录字数（含时间戳前缀，截断后计数）。"""
    return len(render_transcript(req, max_chars)[0])


def length_guidance(mode: NoteMode, source_chars: int) -> str:
    """把字数 / 章节要求讲清楚，并且和后端校验用的是同一套数字。

    关键：转录很短时明确告诉模型「不要为凑字数编内容」，
    否则提示词里的固定字数目标会诱导模型造假。
    """
    min_chars, min_chapters = density_floor(mode, source_chars)
    if source_chars and source_chars < SHORT_SOURCE_CHARS:
        return (
            f"【本课转录只有约 {source_chars} 字，属于短时讲解】章节 {min_chapters}-{max(min_chapters, 2)} 个即可，"
            f"正文不少于 {min_chars} 字。以「不编造」为最高优先级："
            "课堂没讲的内容不要补，宁可写得少，也不要添加课外知识、不要虚构例题数据或答案。"
        )
    return (
        f"【长度要求】{mode} 模式正文不少于 {min_chars} 字、至少 {min_chapters} 个章节；"
        "所有内容仍必须来自课堂转录，不得为凑字数扩写课堂没讲的部分。"
    )


def render_transcript(req: GenerateNoteRequest, max_chars: int) -> tuple[str, bool]:
    """把转录拼成带时间戳的文本，超长截断。返回 (文本, 是否被截断)。"""
    source = req.transcript
    lines = [
        "[{0:02d}:{1:02d}] {2}{3}".format(
            int(s.start // 60), int(s.start % 60), f"{s.speaker}：" if s.speaker else "", s.text
        )
        for s in source.segments
        if s.text.strip()
    ]
    body = "\n".join(lines) if lines else source.text
    body = body.strip()
    if len(body) > max_chars:
        return body[:max_chars], True
    return body, False


def build_messages(req: GenerateNoteRequest, max_chars: int) -> list[dict[str, str]]:
    transcript, truncated = render_transcript(req, max_chars)
    meta = {
        "courseName": req.course_name,
        "chapterLabel": req.chapter_label or "（未提供，请按内容自拟）",
        "style": req.style,
        "mode": req.mode,
        "durationSeconds": req.transcript.duration,
    }
    user = f"""【本课信息】
{json.dumps(meta, ensure_ascii=False, indent=2)}

【行文风格 style={req.style}】{STYLE_GUIDE[req.style]}

【详细程度 mode={req.mode}】{MODE_GUIDE[req.mode]}

{length_guidance(req.mode, len(transcript))}

【课堂转录原文{"（已按长度截断）" if truncated else ""}】
{transcript}

现在只输出一个符合上述结构的 JSON 对象。"""
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def repair_messages(messages: list[dict[str, str]], problem: str) -> list[dict[str, str]]:
    """模型输出没通过校验时，把具体错误原样退回，要求只修结构、不改内容。"""
    extra = {
        "role": "user",
        "content": (
            "你上一次的输出没有通过结构校验，错误如下：\n"
            f"{problem}\n"
            "请保持内容只来自课堂转录，修正结构后重新只输出一个合法 JSON 对象，"
            "不要输出任何解释、不要代码块。"
        ),
    }
    return messages + [extra]
