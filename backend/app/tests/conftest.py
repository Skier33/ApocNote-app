"""pytest 公共装置。

说明（重要，避免被当成「假数据冒充 AI」）：
- 这里的 QwenStub 是 **httpx.MockTransport 测试替身**，只在 pytest 进程内生效，
  用来在没有真实密钥的环境下验证「请求构造 → JSON 解析 → Pydantic 校验 → 落库」整条链路；
- 生产代码（app/services/qwen_service.py）里没有任何 Mock 分支，
  create_app() 不传 transport 时走真实网络；
- 真实密钥下的端到端验证请用 backend/scripts/live_check.py。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.job_store import job_store

# ------------------------------------------------------------------ 手写课堂文本

COURSE_NAME = "高中物理·选修 3-5"
CHAPTER_LABEL = "动量守恒定律"

# 每段 (start, end, text)，模拟 Paraformer 之后的分段转录
SEGMENTS: list[tuple[int, int, str]] = [
    (0, 26, "同学们好，今天我们继续讲第十六章，动量守恒定律。先把上节课的动量定理复习一下："
            "物体所受合外力的冲量等于它动量的变化，写成公式就是 F 合 乘以 t 等于 mv 撇 减 mv。"),
    (26, 58, "注意，动量定理研究的始终是单个物体。那我们今天要看的是系统——把两个或几个物体放在一起当作一个整体。"
            "系统内部的相互作用力叫内力，系统以外的物体施加的力叫外力，这两个概念一定要分清。"),
    (58, 96, "现在做推导。两个小球在光滑水平面上碰撞，甲的质量 m 一，碰前速度 v 一；乙的质量 m 二，碰前速度 v 二。"
             "碰撞时甲对乙的作用力是 F 一，乙对甲的反作用力是 F 二，根据牛顿第三定律，F 一对 F 二总是大小相等、方向相反。"
             "碰撞时间很短，可以认为相同，所以 F 一 t 等于负的 F 二 t，也就是甲乙各自的冲量大小相等、方向相反。"),
    (96, 130, "再对两个物体分别用动量定理：对乙有 F 一 t 等于 m 二 v 二 撇 减 m 二 v 二；对甲有 F 二 t 等于 m 一 v 一 撇 减 m 一 v 一。"
              "两式相加，左边互为相反数抵消，得到 0 等于 m 一 v 一 撇 加 m 二 v 二 撇 减 m 一 v 一 减 m 二 v 二。"),
    (130, 168, "移项就是我们要的结论：m 一 v 一 加 m 二 v 二 等于 m 一 v 一 撇 加 m 二 v 二 撇。"
               "左边是碰撞前系统的总动量，右边是碰撞后系统的总动量，这就是动量守恒定律。"
               "用文字表述：一个系统不受外力，或者所受外力之和为零，这个系统的总动量保持不变。"),
    (168, 205, "成立条件我强调三种情况。第一种，系统不受外力，或者外力矢量和为零，这是严格条件。"
               "第二种，内力远大于外力，比如碰撞、爆炸，作用时间极短，外力可以忽略，属于近似守恒。"
               "第三种，某个方向上外力为零，那么只在这个方向上动量守恒——斜面上滑行的物体就可以这样处理。"),
    (205, 240, "解题要注意矢量性。公式里的 v 都是矢量，必须先规定正方向，与正方向相反的代负值。"
               "同时要注意同时性，所有速度必须是同一时刻的，不能一个取碰前一个取碰后中点。"),
    (240, 285, "看课本例题。光滑水平面上有一个质量 m 一 等于 0.4 千克的小车，以 v 一 等于 3 米每秒的速度向右运动，"
               "迎面有一个质量 m 二 等于 0.2 千克的小球以 v 二 等于 6 米每秒的速度向左飞来，碰撞后两物体粘在一起运动。"
               "求碰后共同速度的大小和方向。"),
    (285, 330, "解：取向右为正方向。小车速度 v 一 等于正 3 米每秒，小球向左，v 二 等于负 6 米每秒。"
               "碰撞过程水平方向不受外力，动量守恒，列式 m 一 v 一 加 m 二 v 二 等于 m 一 加 m 二 的和 乘以 v。"
               "代入数据：0.4 乘 3 加 0.2 乘负 6，等于 1.2 减 1.2，等于 0。所以共同速度 v 等于 0，两物体碰后都停下来。"),
    (330, 365, "这个结果看着意外，其实很合理：碰撞前系统的总动量本来就是零。"
              "有同学一上来就写 0.4 乘 3 加 0.2 乘 6 等于 2.4，再除以 0.6 得到 4 米每秒，这就错在没规定正方向，"
              "把矢量当成标量直接相加了。这是本节课第一个易错点。"),
    (365, 400, "第二个易错点是研究对象不清。系统要选得恰当，如果把小车和小球算一个系统，"
               "竖直方向重力与支持力平衡，水平方向无外力，动量守恒；"
               "但若把地球也算进来，就要考虑更大的系统，通常不必要。"),
    (400, 435, "再补一个反冲的例子：火箭在真空中加速靠的是向下喷出气体，气体给火箭反作用力。"
               "原来火箭和燃料组成的系统总动量为零，喷出气体后，气体动量向下，火箭动量向上，系统总动量仍然为零，所以是守恒的。"
               "这类问题记住一句话：原来静止的系统向两个方向分开，m 一 v 一 等于负的 m 二 v 二。"),
    (435, 470, "最后总结三点：第一，动量守恒的研究对象是系统，先分清内力和外力；"
               "第二，守恒条件有三种，严格为零、内力远大于外力、某方向外力为零；"
               "第三，列式之前先规定正方向，这是解动量题的第一步。"),
    (470, 500, "课后作业：课本第 24 页练习第 2 题和第 3 题，另外做完学案上第 5 题——"
               "质量不同的两滑块在气垫导轨上碰撞，判断哪个方向动量守恒。下节课我们讲碰撞中的能量关系。"),
]

TRANSCRIPT_TEXT = "\n".join(text for _, _, text in SEGMENTS)

TRANSCRIPT: dict[str, Any] = {
    "text": TRANSCRIPT_TEXT,
    "duration": 500,
    "segments": [
        {"start": start, "end": end, "speaker": "教师", "text": text} for start, end, text in SEGMENTS
    ],
}

GENERATE_BODY: dict[str, Any] = {
    "courseName": COURSE_NAME,
    "courseId": "course-physics-3-5",
    "chapterLabel": CHAPTER_LABEL,
    "style": "standard",
    "mode": "detailed",
    "file": {"name": "物理第16章.mp3", "size": 12345678, "type": "audio/mpeg", "kind": "audio", "duration": 500},
    "transcript": TRANSCRIPT,
}

# ------------------------------------------------------------------ 模型输出的替身

FAKE_DRAFT: dict[str, Any] = {
    "title": "动量守恒定律",
    "teacher": "",
    "summary": (
        "本节课从动量定理出发，把研究对象由单个物体扩展到系统，通过光滑水平面上两球碰撞的推导，"
        "得到动量守恒定律 m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′，并系统梳理了三条成立条件："
        "外力矢量和为零、内力远大于外力、某方向外力为零。课程强调解题先规定正方向的矢量性与同时性要求，"
        "通过小车与小球完全非弹性碰撞的例题算出碰后共同速度为零，指出不加正方向直接把速度相加是主要易错点，"
        "最后以火箭反冲说明初动量为零的系统分开后动量等值反向，并布置了课本与学案作业。"
    ),
    "keywords": ["动量守恒定律", "系统", "内力与外力", "矢量性", "同时性", "完全非弹性碰撞", "反冲"],
    "chapters": [
        {
            "title": "从动量定理到系统",
            "minutes": 4,
            "blocks": [
                {
                    "type": "text",
                    "heading": "复习与引入",
                    "paragraphs": [
                        "上节课的动量定理：物体所受合外力的冲量等于它动量的变化，即 F合t = mv′ − mv，研究的始终是单个物体。",
                        "本节课把研究对象扩展到系统：两个或几个物体放在一起当作一个整体，系统内部的相互作用力叫内力，系统以外的物体施加的力叫外力。",
                    ],
                },
                {
                    "type": "knowledge",
                    "heading": "核心概念",
                    "items": [
                        {
                            "title": "系统与内力、外力",
                            "paragraphs": [
                                "系统是被选作研究对象的若干物体组成的整体，选不同的系统，某个力是内力还是外力就会不同。",
                                "内力总是成对出现、等大反向，因此内力对系统的总冲量为零，它只能让动量在系统内部转移，不能改变系统总动量。",
                            ],
                            "bullets": ["内力改变系统内各物体的动量", "外力才能改变系统的总动量"],
                            "detailOnly": True,
                        }
                    ],
                },
            ],
        },
        {
            "title": "动量守恒定律的推导与内容",
            "minutes": 8,
            "blocks": [
                {
                    "type": "knowledge",
                    "heading": "定律内容",
                    "items": [
                        {
                            "title": "动量守恒定律",
                            "paragraphs": [
                                "文字表述：一个系统不受外力，或者所受外力之和为零，这个系统的总动量保持不变。",
                                "两物体碰撞的表达式为 m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′，左边是碰前系统总动量，右边是碰后系统总动量。",
                            ],
                            "formulaRefs": ["f-law"],
                        }
                    ],
                },
                {
                    "type": "formula",
                    "heading": "核心公式",
                    "items": [
                        {
                            "id": "f-law",
                            "name": "动量守恒定律（两体碰撞）",
                            "display": "m_{1}v_{1} + m_{2}v_{2} = m_{1}v_{1}′ + m_{2}v_{2}′",
                            "note": "v 均为矢量，须先规定正方向；条件为系统不受外力或外力矢量和为零。",
                        },
                        {
                            "id": "f-impulse",
                            "name": "动量定理",
                            "display": "F_{合}t = mv′ - mv",
                            "note": "研究对象是单个物体，是本节推导的出发点。",
                        },
                    ],
                },
                {
                    "type": "example",
                    "heading": "课堂例题",
                    "items": [
                        {
                            "id": "e-cart",
                            "title": "小车与迎面小球的完全非弹性碰撞",
                            "topic": "动量守恒定律的应用、正方向的规定",
                            "problem": "光滑水平面上质量 m₁ = 0.4 kg 的小车以 v₁ = 3 m/s 向右运动，质量 m₂ = 0.2 kg 的小球以 v₂ = 6 m/s 迎面（向左）飞来，碰撞后两物体粘在一起运动，求碰后共同速度的大小和方向。",
                            "steps": [
                                "取向右为正方向，则 v₁ = +3 m/s，小球向左，v₂ = −6 m/s。",
                                "碰撞过程水平方向不受外力，系统动量守恒：m₁v₁ + m₂v₂ = (m₁ + m₂)v。",
                                "代入数据：0.4 × 3 + 0.2 × (−6) = 1.2 − 1.2 = 0。",
                                "解得 v = 0 ÷ 0.6 = 0 m/s。",
                            ],
                            "answer": "碰后共同速度为 0，两物体都停下来（无方向）。",
                            "hint": "碰前系统总动量本来就是零，碰后为零是合理结果。",
                        }
                    ],
                },
                {
                    "type": "pitfall",
                    "heading": "易错点",
                    "items": [
                        {
                            "id": "p-sign",
                            "title": "不把速度当矢量，直接相加",
                            "wrong": "写 0.4 × 3 + 0.2 × 6 = 2.4，再除以 0.6 得到 4 m/s。",
                            "right": "先规定正方向，反向的速度代负值：0.4 × 3 + 0.2 × (−6) = 0。",
                            "reason": "动量是矢量，动量守恒表达式是矢量式，没正方向就没有符号，直接相加把矢量当成了标量。",
                        },
                        {
                            "id": "p-system",
                            "title": "研究对象（系统）选得不清楚",
                            "wrong": "不明确把哪些物体算作系统就列守恒式。",
                            "right": "把小车与小球视为一个系统：竖直方向重力与支持力平衡，水平方向无外力，系统动量守恒。",
                            "reason": "是否守恒取决于所选系统，对象不清就无法判断内力与外力。",
                        },
                    ],
                },
                {
                    "type": "callout",
                    "tone": "warn",
                    "heading": "列式前的第一步",
                    "content": "必须先规定正方向，并且所有速度取同一时刻的值（同时性）：不能一个取碰前、一个取碰过程中间。",
                },
            ],
        },
        {
            "title": "成立条件、反冲与小结",
            "minutes": 9,
            "blocks": [
                {
                    "type": "list",
                    "heading": "守恒的三种情况",
                    "ordered": True,
                    "items": [
                        "严格条件：系统不受外力，或外力矢量和为零。",
                        "近似守恒：内力远大于外力，如碰撞、爆炸，作用时间极短，外力可忽略。",
                        "单向守恒：某方向上外力为零，则只在该方向上动量守恒，斜面上滑行的物体可这样处理。",
                    ],
                },
                {
                    "type": "knowledge",
                    "heading": "反冲现象",
                    "items": [
                        {
                            "title": "原来静止的系统分开",
                            "paragraphs": [
                                "火箭在真空中加速靠向下喷出气体，气体给火箭反作用力；系统初动量为零，喷气后气体动量向下、火箭动量向上，总动量仍为零。",
                                "结论：原来静止的系统向两个方向分开时，m₁v₁ = −m₂v₂。",
                            ],
                        }
                    ],
                },
            ],
        },
    ],
    "keyTakeaways": [
        "动量守恒的研究对象是系统，先分清内力与外力。",
        "守恒条件有三种：外力为零、内力远大于外力、某方向外力为零。",
        "表达式 m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′ 是矢量式，列式前先规定正方向。",
        "速度必须取同一时刻（同时性）。",
        "完全非弹性碰撞碰后共速，本题结果为零是因为碰前总动量为零。",
    ],
    "homework": ["课本第 24 页练习第 2 题", "课本第 24 页练习第 3 题", "学案第 5 题：气垫导轨上两滑块碰撞，判断哪个方向动量守恒"],
}

FAKE_CONCISE_DRAFT: dict[str, Any] = {
    "title": "动量守恒定律（要点）",
    "teacher": "",
    "summary": "本课由动量定理过渡到系统，推出动量守恒定律 m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′，列出三条成立条件，强调先规定正方向，并以小车与小球碰撞为例算得碰后速度为零。",
    "keywords": ["动量守恒定律", "系统", "正方向", "反冲"],
    "chapters": [
        {
            "title": "定律与条件",
            "blocks": [
                {
                    "type": "knowledge",
                    "items": [
                        {"title": "动量守恒定律", "paragraphs": ["系统不受外力或外力之和为零时，总动量保持不变。"]}
                    ],
                },
                {
                    "type": "formula",
                    "items": [{"name": "两体碰撞", "display": "m_{1}v_{1} + m_{2}v_{2} = m_{1}v_{1}′ + m_{2}v_{2}′"}],
                },
            ],
        },
        {
            "title": "解题与易错",
            "blocks": [
                {
                    "type": "list",
                    "items": ["先规定正方向，反向代负值。", "速度取同一时刻。", "内力远大于外力时可近似守恒。"],
                },
                {
                    "type": "pitfall",
                    "items": [
                        {"title": "矢量当标量", "wrong": "直接相加得 4 m/s", "right": "0.4×3+0.2×(−6)=0", "reason": "没规定正方向"}
                    ],
                },
            ],
        },
    ],
    "keyTakeaways": ["研究对象是系统", "列式前先定正方向", "外力为零或内力远大于外力才守恒"],
    "homework": ["课本第 24 页练习第 2、3 题"],
}


# ------------------------------------------------------------------ 测试替身


def chat_response(draft: dict[str, Any], *, status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code,
        json={
            "id": "chatcmpl-test",
            "model": "qwen-plus",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": json.dumps(draft, ensure_ascii=False)},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 900, "completion_tokens": 1200},
        },
    )


def error_response(status_code: int, message: str) -> httpx.Response:
    return httpx.Response(status_code, json={"error": {"message": message, "type": "invalid_request_error"}})


class QwenStub:
    """按队列吐出响应，并记录后端发出的每一次请求。"""

    def __init__(self, first: Optional[Callable[[httpx.Request], httpx.Response]] = None) -> None:
        self.calls: list[httpx.Request] = []
        self.bodies: list[dict[str, Any]] = []
        self.queue: list[Callable[[httpx.Request], httpx.Response]] = []
        if first:
            self.queue.append(first)

    def queue_draft(self, draft: dict[str, Any]) -> None:
        self.queue.append(lambda request: chat_response(draft))

    def queue_status(self, status_code: int, message: str = "upstream error") -> None:
        self.queue.append(lambda request: error_response(status_code, message))

    def queue_exception(self, exc: Exception) -> None:
        self.queue.append(lambda request: (_ for _ in ()).throw(exc))

    def queue_text(self, text: str, finish_reason: str = "stop") -> None:
        def _handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": finish_reason}
                    ]
                },
            )

        self.queue.append(_handler)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        self.bodies.append(json.loads(request.content.decode("utf-8")))
        if self.queue:
            return self.queue.pop(0)(request)
        return chat_response(FAKE_DRAFT)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    @property
    def last_messages(self) -> list[dict[str, str]]:
        return self.bodies[-1]["messages"]


# ------------------------------------------------------------------ fixtures


@pytest.fixture(autouse=True)
def _clear_jobs():
    job_store.clear()
    yield
    job_store.clear()


@pytest.fixture
def settings_factory(tmp_path: Path) -> Callable[..., Settings]:
    db_counter = {"n": 0}

    def _make(**overrides: Any) -> Settings:
        db_counter["n"] += 1
        base: dict[str, Any] = {
            # 固定用 Qwen，避免开发者本机 AI_PROVIDER=deepseek 把整套测试带偏；
            # DeepSeek 的用例在 test_deepseek.py 里显式覆盖这两项。
            "ai_provider": "qwen",
            "dashscope_api_key": "sk-test-fake-key-for-unit-tests",
            "deepseek_api_key": "",
            "database_url": f"sqlite:///{tmp_path / f'apocnote-{db_counter['n']}.db'}",
            "qwen_repair_retries": 1,
            "deepseek_repair_retries": 1,
            "qwen_timeout_seconds": 5,
            "deepseek_timeout_seconds": 5,
            "log_level": "WARNING",
        }
        base.update(overrides)
        return Settings(**base)

    return _make


@pytest.fixture
def stub() -> QwenStub:
    return QwenStub()


@pytest.fixture
def make_client(settings_factory: Callable[..., Settings], stub: QwenStub) -> Callable[..., TestClient]:
    def _make(**overrides: Any) -> TestClient:
        conf = settings_factory(**overrides)
        app = create_app(conf, transport=stub.transport)
        client = TestClient(app)
        client.__enter__()  # 触发 lifespan（建表 + 初始化 QwenClient）
        return client

    return _make


@pytest.fixture
def client(make_client: Callable[..., TestClient]) -> Iterable[TestClient]:
    generated = make_client()
    yield generated
    generated.__exit__(None, None, None)


@pytest.fixture
def generated_note(client: TestClient, stub: QwenStub) -> dict[str, Any]:
    stub.queue_draft(FAKE_DRAFT)
    response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
    assert response.status_code == 200, response.text
    return response.json()
