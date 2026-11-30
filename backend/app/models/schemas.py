"""前后端数据契约（Pydantic v2）。

命名规则（写死，勿随意改）
------------------------------------------------------------
1. 笔记族（ClassNote / NoteChapter / NoteBlock / KnowledgeItem / Formula /
   SolvedExample / Pitfall / TranscribeResult / GenerateNoteRequest …）
   Python 内部用 snake_case 字段名，**进出 JSON 一律 camelCase**
   —— 因为前端 src/types/index.ts 里的 ClassNote 就是 camelCase，
   这样前端拿到响应可直接当 ClassNote 用，不需要任何二次映射。
   实现方式：CamelModel.alias_generator = to_camel + populate_by_name=True，
   FastAPI 的 response_model 序列化默认 by_alias=True。
   入参同时接受 camelCase 与 snake_case（populate_by_name），便于联调。

2. ClassQuestion（课堂题目）家族**保持 snake_case**：
   question_id / question_type / question_source / answer / solution /
   source_time / source_start / needs_review / evidence …
   这是前端 normalizeClassQuestions() 透传的既有契约，不做驼峰转换。
   注意 answer / solution 允许为 null（课堂上没给出时）。

3. 枚举字面量与前端完全一致：
   style: standard|elegant|book|lively，mode: detailed|concise，
   status: idle|running|success|error，
   question_type: 选择题|填空题|计算题|证明题|简答题|其他，
   question_source: 课堂例题|课堂练习|课后作业|课堂提问，
   confidence: high|medium|low，callout.tone: tip|warn|note。
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# ------------------------------------------------------------------ 命名工具


def to_camel(name: str) -> str:
    """lesson_date -> lessonDate；已是驼峰则原样保留。"""
    parts = name.split("_")
    return parts[0] + "".join(word.capitalize() for word in parts[1:] if word)


class CamelModel(BaseModel):
    """笔记族模型：JSON 出 camelCase，入参兼容 snake_case。"""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="ignore",
        str_strip_whitespace=True,
    )


class SnakeModel(BaseModel):
    """ClassQuestion 家族：JSON 保持 snake_case。"""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True, populate_by_name=True)


# ------------------------------------------------------------------ 枚举

NoteStyle = Literal["standard", "elegant", "book", "lively"]
NoteMode = Literal["detailed", "concise"]
MediaKind = Literal["audio", "video"]
# 兼容第二阶段内存任务（idle/running/success/error）与第四阶段持久化任务
JobStatus = Literal[
    "idle",
    "running",
    "success",
    "error",
    "uploaded",
    "extracting_audio",
    "uploading_to_oss",
    "submitting_asr",
    "transcribing",
    "generating_note",
    "extracting_questions",
    "completed",
    "failed",
]
BlockTone = Literal["tip", "warn", "note"]
ClassQuestionType = Literal["选择题", "填空题", "计算题", "证明题", "简答题", "其他"]
ClassQuestionSource = Literal["课堂例题", "课堂练习", "课后作业", "课堂提问"]
QuestionConfidence = Literal["high", "medium", "low"]

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^\d{2}:\d{2}:\d{2}$")


# ------------------------------------------------------------------ 转录 / 文件

class TranscriptSegment(CamelModel):
    start: float = 0
    end: float = 0
    speaker: str = ""
    text: str


class TranscribeResult(CamelModel):
    text: str
    duration: float = 0
    segments: list[TranscriptSegment] = Field(default_factory=list)

    @model_validator(mode="after")
    def _need_content(self) -> "TranscribeResult":
        if not self.text.strip() and not any(s.text.strip() for s in self.segments):
            raise ValueError("转录文本 transcript 为空：笔记必须来自真实课堂文本")
        return self


class UploadedFileMeta(CamelModel):
    name: str
    size: int = 0
    type: str = ""
    kind: MediaKind = "audio"
    duration: float = 0


# ------------------------------------------------------------------ 笔记内容模型

class Formula(CamelModel):
    id: str = ""
    name: str
    display: str = ""
    note: Optional[str] = None

    @field_validator("display")
    @classmethod
    def _display_ok(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("公式 display 不能为空")
        return value


class KnowledgeItem(CamelModel):
    id: str = ""
    title: str = Field(min_length=1)
    paragraphs: list[str] = Field(default_factory=list)
    bullets: Optional[list[str]] = None
    formula_refs: Optional[list[str]] = None
    detail_only: Optional[bool] = None

    @model_validator(mode="after")
    def _content(self) -> "KnowledgeItem":
        body = [p for p in self.paragraphs if p.strip()]
        if not body:
            raise ValueError(f"知识点「{self.title}」缺少正文段落")
        self.paragraphs = body
        if self.bullets is not None:
            self.bullets = [b for b in self.bullets if b.strip()]
        return self


class SolvedExample(CamelModel):
    id: str = ""
    title: str = Field(min_length=1)
    topic: str = ""
    problem: str = ""
    steps: list[str] = Field(default_factory=list)
    answer: str = ""
    hint: Optional[str] = None
    variation: Optional[str] = None

    @model_validator(mode="after")
    def _content(self) -> "SolvedExample":
        if not self.problem.strip():
            raise ValueError(f"例题「{self.title}」缺少题干")
        steps = [s for s in self.steps if s.strip()]
        if not steps:
            raise ValueError(f"例题「{self.title}」缺少解题步骤")
        if not self.answer.strip():
            raise ValueError(
                f"例题「{self.title}」缺少答案——课堂上没给出答案时应当整题不收录，不允许编造"
            )
        self.steps = steps
        return self


class Pitfall(CamelModel):
    id: str = ""
    title: str = Field(min_length=1)
    wrong: str = Field(min_length=1)
    right: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class TextBlock(CamelModel):
    id: str = ""
    type: Literal["text"] = "text"
    heading: Optional[str] = None
    paragraphs: list[str] = Field(default_factory=list)
    detail_only: Optional[bool] = None

    @model_validator(mode="after")
    def _content(self) -> "TextBlock":
        self.paragraphs = [p for p in self.paragraphs if p.strip()]
        if not self.paragraphs:
            raise ValueError("text block 至少要有 1 段正文")
        return self


class KnowledgeBlock(CamelModel):
    id: str = ""
    type: Literal["knowledge"] = "knowledge"
    heading: Optional[str] = None
    items: list[KnowledgeItem] = Field(default_factory=list)
    detail_only: Optional[bool] = None

    @field_validator("items")
    @classmethod
    def _items(cls, value: list[KnowledgeItem]) -> list[KnowledgeItem]:
        if not value:
            raise ValueError("knowledge block 至少要有 1 个知识点")
        return value


class FormulaBlock(CamelModel):
    id: str = ""
    type: Literal["formula"] = "formula"
    heading: Optional[str] = None
    items: list[Formula] = Field(default_factory=list)

    @field_validator("items")
    @classmethod
    def _items(cls, value: list[Formula]) -> list[Formula]:
        if not value:
            raise ValueError("formula block 至少要有 1 条公式")
        return value


class ExampleBlock(CamelModel):
    id: str = ""
    type: Literal["example"] = "example"
    heading: Optional[str] = None
    items: list[SolvedExample] = Field(default_factory=list)

    @field_validator("items")
    @classmethod
    def _items(cls, value: list[SolvedExample]) -> list[SolvedExample]:
        if not value:
            raise ValueError("example block 至少要有 1 道例题")
        return value


class PitfallBlock(CamelModel):
    id: str = ""
    type: Literal["pitfall"] = "pitfall"
    heading: Optional[str] = None
    items: list[Pitfall] = Field(default_factory=list)

    @field_validator("items")
    @classmethod
    def _items(cls, value: list[Pitfall]) -> list[Pitfall]:
        if not value:
            raise ValueError("pitfall block 至少要有 1 条易错点")
        return value


class ListBlock(CamelModel):
    id: str = ""
    type: Literal["list"] = "list"
    heading: Optional[str] = None
    ordered: bool = False
    items: list[str] = Field(default_factory=list)
    detail_only: Optional[bool] = None

    @field_validator("items")
    @classmethod
    def _items(cls, value: list[str]) -> list[str]:
        items = [v for v in value if v.strip()]
        if not items:
            raise ValueError("list block 至少要有 1 条内容")
        return items


class TableBlock(CamelModel):
    id: str = ""
    type: Literal["table"] = "table"
    heading: Optional[str] = None
    columns: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    caption: Optional[str] = None
    detail_only: Optional[bool] = None

    @model_validator(mode="after")
    def _shape(self) -> "TableBlock":
        if len(self.columns) < 2:
            raise ValueError("table block 至少要有 2 列")
        width = len(self.columns)
        for i, row in enumerate(self.rows):
            if len(row) != width:
                raise ValueError(f"表格第 {i + 1} 行有 {len(row)} 个单元格，列数为 {width}")
        if not self.rows:
            raise ValueError("table block 至少要有 1 行数据")
        return self


class CalloutBlock(CamelModel):
    id: str = ""
    type: Literal["callout"] = "callout"
    tone: BlockTone = "note"
    heading: str = Field(min_length=1)
    content: str = Field(min_length=1)


NoteBlock = Annotated[
    Union[
        TextBlock,
        KnowledgeBlock,
        FormulaBlock,
        ExampleBlock,
        PitfallBlock,
        ListBlock,
        TableBlock,
        CalloutBlock,
    ],
    Field(discriminator="type"),
]


class NoteChapter(CamelModel):
    id: str = ""
    title: str = Field(min_length=1)
    minutes: Optional[int] = None
    blocks: list[NoteBlock] = Field(default_factory=list)

    @field_validator("blocks")
    @classmethod
    def _blocks(cls, value: list[Any]) -> list[Any]:
        if not value:
            raise ValueError("章节至少要有 1 个内容块")
        return value

    @field_validator("minutes")
    @classmethod
    def _minutes(cls, value: Optional[int]) -> Optional[int]:
        if value is not None and value < 0:
            raise ValueError("minutes 不能为负")
        return value


# ------------------------------------------------------------------ 课堂题目（snake_case 契约）

class QuestionOption(SnakeModel):
    key: str
    text: str


class ClassQuestion(SnakeModel):
    question_id: str = ""
    question_type: ClassQuestionType = "其他"
    question_source: ClassQuestionSource = "课堂例题"
    question_content: str = Field(min_length=1)
    options: list[QuestionOption] = Field(default_factory=list)
    # 铁律：课堂上明确给出才有值，否则为 null
    answer: Optional[str] = None
    solution: Optional[str] = None
    source_time: str = "00:00:00"
    source_start: float = 0
    confidence: QuestionConfidence = "medium"
    needs_review: bool = False
    evidence: str = ""
    repeated_at: Optional[list[str]] = None
    review_reason: Optional[str] = None

    @field_validator("source_time")
    @classmethod
    def _time_format(cls, value: str) -> str:
        if not TIME_RE.match(value):
            raise ValueError(f"source_time 必须是 HH:MM:SS，收到 {value!r}")
        return value


# ------------------------------------------------------------------ ClassNote

class ClassNote(CamelModel):
    id: str = ""
    title: str = Field(min_length=1)
    course_id: str = ""
    course_name: str = ""
    chapter_label: str = ""
    lesson_date: str = ""
    style: NoteStyle = "standard"
    mode: NoteMode = "detailed"
    summary: str = Field(min_length=1)
    keywords: list[str] = Field(default_factory=list)
    teacher: str = ""
    audio_duration: float = 0
    chapters: list[NoteChapter] = Field(default_factory=list)
    key_takeaways: list[str] = Field(default_factory=list)
    homework: Optional[list[str]] = None
    # 第二阶段：完整题目抽取链未实现，恒为 []（绝不从笔记摘要反推题目）
    class_questions: Optional[list[ClassQuestion]] = None
    transcript: Optional[list[TranscriptSegment]] = None
    created_at: int = 0
    updated_at: int = 0
    source: Optional[UploadedFileMeta] = None

    @field_validator("keywords", "key_takeaways", "homework")
    @classmethod
    def _clean_list(cls, value: Optional[list[str]]) -> Optional[list[str]]:
        if value is None:
            return None
        return [v.strip() for v in value if v and v.strip()]

    @field_validator("lesson_date")
    @classmethod
    def _date(cls, value: str) -> str:
        if value and not DATE_RE.match(value):
            raise ValueError(f"lessonDate 必须是 YYYY-MM-DD，收到 {value!r}")
        return value

    @model_validator(mode="after")
    def _content(self) -> "ClassNote":
        if not self.summary.strip():
            raise ValueError("缺少课堂摘要 summary")
        if not self.keywords:
            raise ValueError("缺少关键词 keywords")
        if not self.chapters:
            raise ValueError("缺少章节 chapters")
        if not self.key_takeaways:
            raise ValueError("缺少本节总结 keyTakeaways")
        return self


class NoteDraft(CamelModel):
    """Qwen 需要返回的结构。id / 时间戳 / 课程信息由后端补齐，模型不许自己编。"""

    title: str = Field(min_length=1)
    teacher: str = ""
    summary: str = Field(min_length=1)
    keywords: list[str] = Field(default_factory=list)
    chapters: list[NoteChapter] = Field(default_factory=list)
    key_takeaways: list[str] = Field(default_factory=list)
    homework: list[str] = Field(default_factory=list)

    @field_validator("keywords", "key_takeaways", "homework")
    @classmethod
    def _clean_list(cls, value: list[str]) -> list[str]:
        return [v.strip() for v in value if v and v.strip()]

    @model_validator(mode="after")
    def _content(self) -> "NoteDraft":
        if not self.summary.strip():
            raise ValueError("模型输出缺少课堂摘要 summary")
        if len(self.keywords) < 2:
            raise ValueError("模型输出的关键词少于 2 个")
        if not self.chapters:
            raise ValueError("模型输出没有章节划分")
        if not self.key_takeaways:
            raise ValueError("模型输出缺少本节总结 keyTakeaways")
        return self


# ------------------------------------------------------------------ 请求 / 响应

class GenerateNoteRequest(CamelModel):
    """对应前端 GenerateNoteRequest。

    raw（File）经 JSON.stringify 后自然消失，这里显式接收并忽略，避免 422。
    本阶段笔记内容唯一来源是 transcript（真实课堂文本）。
    jobId 可选：来自 POST /asr 的持久化任务号，传入后会把「生成笔记」并入同一条任务链。
    """

    course_name: str = Field(min_length=1)
    course_id: Optional[str] = None
    chapter_label: Optional[str] = None
    style: NoteStyle
    mode: NoteMode
    file: Optional[UploadedFileMeta] = None
    raw: Optional[Any] = None
    transcript: TranscribeResult
    job_id: Optional[str] = None

    @field_validator("course_name")
    @classmethod
    def _course(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("courseName 不能为空")
        return value.strip()


class NotePatchRequest(CamelModel):
    """用户在前端编辑笔记后保存（PATCH）。只更新显式提交的字段。"""

    title: Optional[str] = None
    chapter_label: Optional[str] = None
    style: Optional[NoteStyle] = None
    mode: Optional[NoteMode] = None
    summary: Optional[str] = None
    keywords: Optional[list[str]] = None
    teacher: Optional[str] = None
    chapters: Optional[list[NoteChapter]] = None
    key_takeaways: Optional[list[str]] = None
    homework: Optional[list[str]] = None
    # 课堂题目由前端 classQuestionService 从真实转录识别后回存；空数组合法
    class_questions: Optional[list[ClassQuestion]] = None
    # 仅用于把「识别并保存题目」并入 ASR 任务链，不会写进笔记正文
    job_id: Optional[str] = None

    @model_validator(mode="after")
    def _not_empty(self) -> "NotePatchRequest":
        if not (self.model_fields_set - {"job_id"}):
            raise ValueError("PATCH 请求体不能为空")
        # 这些字段在前端 ClassNote 里是必填的，不能被显式清空（homework / classQuestions 除外）
        must_not_be_null = ("title", "style", "mode", "summary", "keywords", "chapters", "key_takeaways", "teacher")
        cleared = [to_camel(f) for f in must_not_be_null if f in self.model_fields_set and getattr(self, f) is None]
        if cleared:
            raise ValueError(f"这些字段不允许置空：{', '.join(cleared)}")
        if self.title is not None and not self.title.strip():
            raise ValueError("title 不能为空字符串")
        if self.summary is not None and not self.summary.strip():
            raise ValueError("summary 不能为空字符串")
        if self.chapters is not None and not self.chapters:
            raise ValueError("chapters 不能为空数组")
        return self


class JobView(CamelModel):
    """统一任务状态视图：兼容第二阶段内存任务与第四阶段持久化 ASR 任务。

    第四阶段字段（status / currentStage / progress / stagePercent / errorCode /
    errorMessage）来自 SQLite；progress 为 None 表示上游没有提供精确百分比，
    前端必须显示不确定进度，不能自己编数字。
    """

    job_id: str
    kind: str = "note_generate"
    status: JobStatus = "idle"
    current_stage: str = ""
    progress: Optional[int] = None
    stage_percent: Optional[int] = None
    original_filename: str = ""
    file_size: int = 0
    file_type: str = ""
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    # 与前端 GenerationStage 对齐：0 upload | 1 transcribe | 2 analyze | 3 compose | 4 done
    stage_index: int = 0
    percent: Optional[int] = None
    logs: list[str] = Field(default_factory=list)
    error: Optional[str] = None
    note_id: Optional[str] = None
    created_at: int = 0
    updated_at: int = 0


class AsrJobCreated(CamelModel):
    """POST /asr 的快速响应：任务已入库并开始后台处理，ASR 结果稍后用 GET /jobs 查询。"""

    job_id: str
    status: Literal["uploaded"] = "uploaded"
    message: str


class QwenHealth(CamelModel):
    configured: bool
    model: str
    base_url: str
    key_source: Literal["environment", "missing"]
    key_fingerprint: Optional[str] = None


class AIHealth(CamelModel):
    """当前生效的 AI 提供商（AI_PROVIDER=qwen|deepseek）。"""

    provider: Literal["qwen", "deepseek"]
    configured: bool
    model: str
    base_url: str
    key_source: Literal["environment", "missing"]
    key_fingerprint: Optional[str] = None


class AsrHealth(CamelModel):
    """Paraformer / OSS 配置状态；不含任何密钥或 AccessKey 原文。"""

    provider: Literal["paraformer"] = "paraformer"
    configured: bool
    bailian_configured: bool
    oss_configured: bool
    region: str
    model: str
    request_base_url: str
    key_source: Literal["environment", "missing"]


class HealthResponse(CamelModel):
    status: Literal["ok", "degraded"]
    app: str
    version: str
    time: str
    database: dict[str, Any]
    qwen: QwenHealth
    ai: AIHealth
    asr: AsrHealth


class ErrorResponse(CamelModel):
    error: dict[str, Any]
