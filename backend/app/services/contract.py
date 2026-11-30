"""HTTP 响应体与前端 TypeScript 类型（src/types/index.ts）的 null 策略。

规则只有三条，但必须逐字段执行，**不能图省事用 `exclude_none=True`**：

1. `TS_OPTIONAL_FIELDS`：前端写成 `field?: T` 的字段。
   这类字段没有值时必须**整个省略**，返回 `null` 会让 `tsc --strict` 下的
   结构探针直接报「null not assignable」。
2. `NULLABLE_BY_CONTRACT`：前端明确声明 `string | null` 的字段
   （ClassQuestion.answer / solution）。这里的 `null` 是第一阶段定下的硬契约 ——
   「课堂上没给出答案就是 null，不许编」，省略掉反而会让前端读到 undefined 而丢掉语义。
3. 名单之外的 null：说明代码或契约出了新问题，**原样保留并打警告**，
   让它在 ClassNote 复校验 / 前端类型检查时暴露出来，而不是被静默吞掉。

字段名单来自对 src/types/index.ts 与 app/models/schemas.py 的逐字段比对，
改动任何一侧类型时，请同步更新这里（app/tests/test_contract.py 会守住它）。
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("apocnote.contract")

# 前端 `field?: T`（含 ClassNote 主体、各类 block、ClassQuestion、JobView）
TS_OPTIONAL_FIELDS = frozenset(
    {
        # ClassNote
        "homework",
        "classQuestions",
        "transcript",
        "source",
        # NoteChapter / 各类 block
        "minutes",
        "heading",
        "caption",
        "detailOnly",
        # KnowledgeItem / Formula / SolvedExample
        "bullets",
        "formulaRefs",
        "note",
        "hint",
        "variation",
        # ClassQuestion
        "repeated_at",
        "review_reason",
        # JobView（前端 GenerationProgress.error 同样是可选字段）
        "error",
        "noteId",
        # JobView / AudioJobView：未知进度、无错误时省略而不是 null
        "progress",
        "stagePercent",
        "percent",
        "errorCode",
        "errorMessage",
    }
)

# 前端 `string | null`：必须原样保留 null
NULLABLE_BY_CONTRACT = frozenset({"answer", "solution"})


def drop_optional_nulls(value: Any, path: str = "$") -> Any:
    """按上面的三条规则递归处理响应体。"""
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            here = f"{path}.{key}"
            if item is not None:
                result[key] = drop_optional_nulls(item, here)
                continue
            if key in NULLABLE_BY_CONTRACT:
                result[key] = None  # 契约要求保留
            elif key in TS_OPTIONAL_FIELDS:
                continue  # 可选字段：缺省而不是 null
            else:
                logger.warning("契约外字段 %s 为 null，按原样返回以便暴露问题", here)
                result[key] = None
        return result
    if isinstance(value, list):
        return [drop_optional_nulls(item, f"{path}[{index}]") for index, item in enumerate(value)]
    return value
