"""笔记质量校验与 id 补齐。

模型只负责内容，id / 引用完整性 / 信息密度由这里兜底：
- id 缺失时后端统一分配（前端阅读器用 id 做锚点与公式引用）；
- formulaRefs 指向不存在的公式时剔除，避免渲染出空引用；
- detailed / concise 的正文字数必须落在各自区间，防止「两种模式生成同一份东西」。
"""

from __future__ import annotations

from typing import Any, Iterable, Optional
from uuid import uuid4

from ..models.schemas import ClassNote, NoteChapter, NoteMode
from .errors import NoteQualityError

ITEM_PREFIX: dict[str, str] = {"knowledge": "k", "formula": "f", "example": "e", "pitfall": "p"}

# 两种模式的字数 / 章节下限。字数统计口径：各 block 正文 + 课堂摘要 + 本节总结。
DENSITY_RULES: dict[NoteMode, dict[str, int]] = {
    "detailed": {"min_chars": 500, "min_chapters": 2},
    "concise": {"min_chars": 150, "min_chapters": 1, "max_chars": 1500},
}

# 「内容不得少于课堂文本本身能支撑的量」是更高优先级的铁律：
# 转录很短时，固定的 500 字下限会逼模型编造，所以按下式收敛——
#   下限 = min(模式基准下限, max(绝对底线, 转录字数 × SOURCE_RATIO))
# 正常长度的一节课（约 1500 字以上）仍然要求完整下限，标准没有降低。
SOURCE_RATIO = 0.6
ABSOLUTE_MIN_CHARS: dict[NoteMode, int] = {"detailed": 120, "concise": 60}
# 转录短于这个长度视为「短时讲解 / 单个知识点」，章节下限降到 1
SHORT_SOURCE_CHARS = 400


def density_floor(mode: NoteMode, source_chars: int = 0) -> tuple[int, int]:
    """返回 (正文字数下限, 章节数下限)，供质量校验与提示词共用同一套数字。"""
    rule = DENSITY_RULES[mode]
    if source_chars <= 0:
        return rule["min_chars"], rule["min_chapters"]
    min_chars = min(rule["min_chars"], max(ABSOLUTE_MIN_CHARS[mode], int(source_chars * SOURCE_RATIO)))
    min_chapters = 1 if source_chars < SHORT_SOURCE_CHARS else rule["min_chapters"]
    return min_chars, min_chapters


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:8]}"


def _iter_blocks(chapters: Iterable[NoteChapter]) -> Iterable[Any]:
    for chapter in chapters:
        for block in chapter.blocks:
            yield block


def _texts(value: Any) -> list[str]:
    """递归收集所有非空字符串，用来估算正文字数。"""
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, dict):
        return [item for v in value.values() for item in _texts(v)]
    if isinstance(value, (list, tuple, set)):
        return [item for v in value for item in _texts(v)]
    return []


def block_chars(block: Any) -> int:
    data = block.model_dump(mode="json", by_alias=False, exclude_none=True)
    data.pop("id", None)
    data.pop("type", None)
    return sum(len(text.replace(" ", "")) for text in _texts(data))


def note_char_count(chapters: Iterable[NoteChapter], extra: Iterable[str] = ()) -> int:
    total = sum(block_chars(b) for b in _iter_blocks(chapters))
    total += sum(len(str(x)) for x in extra)
    return total


def hydrate_ids(note: ClassNote) -> ClassNote:
    """补齐并去重所有 id（就地修改后返回同一个对象）。"""
    seen: set[str] = set()

    def take(prefix: str, current: Optional[str]) -> str:
        value = (current or "").strip()
        if not value or value in seen:
            value = new_id(prefix)
            while value in seen:
                value = new_id(prefix)
        seen.add(value)
        return value

    for chapter in note.chapters:
        chapter.id = take("ch", chapter.id)
        for block in chapter.blocks:
            block.id = take("b", block.id)
            prefix = ITEM_PREFIX.get(block.type)
            if not prefix:
                continue
            for item in block.items:
                item.id = take(prefix, item.id)

    formula_ids = {f.id for b in _iter_blocks(note.chapters) if b.type == "formula" for f in b.items}
    for block in _iter_blocks(note.chapters):
        if block.type != "knowledge":
            continue
        for item in block.items:
            if item.formula_refs:
                kept = [ref for ref in item.formula_refs if ref in formula_ids]
                item.formula_refs = kept or None
    return note


def check_density(
    mode: NoteMode,
    chapters: Iterable[NoteChapter],
    summary: str,
    takeaways: Iterable[str],
    source_chars: int = 0,
) -> int:
    """信息密度兜底：不达标就抛 NoteQualityError（不降级、不伪造）。

    source_chars 为本次喂给模型的转录字数（0 表示未知，按模式基准下限执行）。
    下限会随转录长度收敛，避免「课堂只讲了两句话，模型必须编到 500 字」。
    """
    chapter_list = list(chapters)
    min_chars, min_chapters = density_floor(mode, source_chars)
    chars = note_char_count(chapter_list, [summary, *takeaways])
    if len(chapter_list) < min_chapters:
        raise NoteQualityError(
            f"{mode} 模式至少需要 {min_chapters} 个章节，模型只给了 {len(chapter_list)} 个",
            details={"mode": mode, "chapters": len(chapter_list)},
        )
    if chars < min_chars:
        raise NoteQualityError(
            f"{mode} 模式正文过少（{chars} 字，要求 ≥{min_chars} 字），信息密度不达标",
            details={"mode": mode, "chars": chars, "min": min_chars, "sourceChars": source_chars},
        )
    max_chars = DENSITY_RULES[mode].get("max_chars")
    if max_chars is not None and chars > max_chars:
        raise NoteQualityError(
            f"concise 模式正文过长（{chars} 字，要求 ≤{max_chars} 字），没有体现简洁版的信息压缩",
            details={"mode": mode, "chars": chars, "max": max_chars},
        )
    return chars


def section_coverage(note: ClassNote) -> dict[str, int]:
    """各必备板块的出现次数，写进任务日志，方便验收「笔记是否完整」。"""
    blocks = list(_iter_blocks(note.chapters))
    counts: dict[str, int] = {
        "chapters": len(note.chapters),
        "blocks": len(blocks),
        "summary": 1 if note.summary else 0,
        "keywords": len(note.keywords),
        "keyTakeaways": len(note.key_takeaways),
        "homework": len(note.homework or []),
        "classQuestions": len(note.class_questions or []),
    }
    for block in blocks:
        counts[block.type] = counts.get(block.type, 0) + 1
    return counts

# vvvvoyager and Skier
