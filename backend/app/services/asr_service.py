"""阿里云百炼 Paraformer 录音文件识别（华北2 北京）。

官方依据（2026-11 核对）：
- 仅华北2（北京）cn-beijing；
- 业务空间专属域名 https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com；
- 异步提交：POST /api/v1/services/audio/asr/transcription，
  请求头必须带 X-DashScope-Async: enable（SDK 自动添加）；
- 任务查询：官方 REST 文档为 POST /api/v1/tasks/{task_id}，
  DashScope Python SDK 2.1.2 内部使用 GET；两种入口都由官方 SDK 处理；
- 结果 JSON 的 sentences[].begin_time / end_time 单位是毫秒；
- results[].subtask_status 必须检查，顶层 SUCCEEDED 也可能包含失败的子任务；
- transcription_url 有效期 24 小时，下载后立即解析入库。

本模块不打印、不返回 API Key；日志只记录任务号与状态，不记录签名后的 OSS URL。
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

import httpx

from ..config import Settings
from .errors import (
    ASRAuthError,
    ASREmptyTranscriptError,
    ASRQueryError,
    ASRRateLimitError,
    ASRResponseInvalidError,
    ASRSubmitError,
    ASRTimeoutError,
    ParaformerNotConfiguredError,
)

logger = logging.getLogger("apocnote.asr")

_MAX_RESULT_BYTES = 64 * 1024 * 1024


@dataclass
class AsrResultFile:
    subtask_status: str = ""
    transcription_url: Optional[str] = None
    code: str = ""
    message: str = ""


@dataclass
class AsrTaskSnapshot:
    task_id: str
    status: str
    results: list[AsrResultFile] = field(default_factory=list)
    code: str = ""
    message: str = ""


class AsrClient(Protocol):
    """后台流水线与测试共同依赖的 ASR 接口（不绑定具体传输方式）。"""

    async def submit(self, file_url: str) -> str: ...

    async def fetch(self, task_id: str) -> AsrTaskSnapshot: ...

    async def download_transcript(self, url: str) -> dict[str, Any]: ...

    async def aclose(self) -> None: ...


def _safe_message(value: Any, limit: int = 500) -> str:
    text = str(value or "").strip().replace("\n", " ")[:limit]
    return text


class ParaformerService:
    def __init__(
        self,
        settings: Settings,
        *,
        http_transport: Optional[httpx.BaseTransport] = None,
        download_transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.settings = settings
        self._http_transport = http_transport
        self._download_transport = download_transport
        self._client: Any = None
        self._download_client: Optional[httpx.AsyncClient] = None

    # ------------------------------------------------------------------ 配置

    @property
    def model(self) -> str:
        return self.settings.paraformer_model

    @property
    def region(self) -> str:
        return self.settings.bailian_region

    @property
    def base_url(self) -> str:
        return self.settings.bailian_base_url

    def require_configured(self) -> None:
        missing = self.settings.bailian_missing_env
        if missing:
            raise ParaformerNotConfiguredError(
                "Paraformer 真实转写未配置（不会返回模拟转写）。"
                f"请在 backend/.env 填写：{', '.join(missing)}。"
                "API Key 必须是华北2（北京）地域的百炼 Key；"
                "Workspace ID 请从百炼控制台「业务空间详情」复制，不要自行编造。"
                "OSS 变量单独配置，不随百炼地域改变。"
            )

    def _get_client(self) -> Any:
        self.require_configured()
        if self._client is None:
            from dashscope import Client  # 延迟导入：缺依赖时只有真实 ASR 不可用

            kwargs: dict[str, Any] = {
                "api_key": self.settings.bailian_api_key.strip(),
                "workspace": self.settings.bailian_workspace_id.strip(),
                "region": self.settings.bailian_region,
                # 单次 HTTP 调用超时；整任务超时由 runner 控制
                "timeout": min(120.0, self.settings.paraformer_timeout_seconds),
                # 不自动重试提交 POST，避免重复建任务；失败交给上层如实报告
                "max_retries": 0,
            }
            if self._http_transport is not None:
                kwargs["http_client"] = httpx.Client(transport=self._http_transport)
            self._client = Client(**kwargs)
        return self._client

    # ------------------------------------------------------------------ 提交 / 查询

    def _parameters(self) -> dict[str, Any]:
        params: dict[str, Any] = {
            # 用户明确要求开启时间戳校准；结果中的 begin_time/end_time 才能映射到 ApocNote
            "timestamp_alignment_enabled": True,
            "diarization_enabled": bool(self.settings.paraformer_diarization_enabled),
        }
        # 官方文档：language_hints 仅 paraformer-v2 支持，配置成 v1 时不要发送
        if self.model == "paraformer-v2" and self.settings.paraformer_language_hints:
            params["language_hints"] = list(self.settings.paraformer_language_hints)
        if self.settings.paraformer_speaker_count:
            params["speaker_count"] = self.settings.paraformer_speaker_count
        return params

    async def submit(self, file_url: str) -> str:
        client = self._get_client()
        try:
            response = await asyncio.to_thread(
                client.audio.asr.jobs.create,
                model=self.model,
                file_urls=[file_url],
                parameters=self._parameters(),
                raw=True,
            )
        except Exception as exc:  # 网络 / SDK 异常
            raise _transport_error("提交", exc) from exc
        body = _body_of(response, "提交")
        _raise_for_status(response.status_code, body, "提交")
        output = body.get("output") if isinstance(body, dict) else None
        task_id = output.get("task_id") if isinstance(output, dict) else None
        if not isinstance(task_id, str) or not task_id.strip():
            raise ASRResponseInvalidError(
                "Paraformer 提交成功但响应里没有 task_id，无法查询任务；不会伪造任务号。"
            )
        logger.info("Paraformer 任务已提交 task=%s model=%s region=%s", task_id, self.model, self.region)
        return task_id.strip()

    async def fetch(self, task_id: str) -> AsrTaskSnapshot:
        client = self._get_client()
        try:
            response = await asyncio.to_thread(
                client.audio.asr.jobs.fetch,
                task_id,
                raw=True,
            )
        except Exception as exc:
            raise _transport_error("查询", exc) from exc
        body = _body_of(response, "查询")
        _raise_for_status(response.status_code, body, "查询")
        output = body.get("output") if isinstance(body, dict) else None
        if not isinstance(output, dict):
            raise ASRResponseInvalidError("Paraformer 查询响应缺少 output，无法判断任务状态。")
        status = str(output.get("task_status") or "").upper().strip()
        if status not in {"PENDING", "RUNNING", "SUCCEEDED", "FAILED"}:
            raise ASRResponseInvalidError(
                f"Paraformer 返回了未知任务状态 {status or '（空）'}；不会按成功处理。"
            )
        results: list[AsrResultFile] = []
        raw_results = output.get("results")
        if raw_results is not None:
            if not isinstance(raw_results, list):
                raise ASRResponseInvalidError("Paraformer 查询响应的 results 不是数组。")
            for item in raw_results:
                if not isinstance(item, dict):
                    raise ASRResponseInvalidError("Paraformer 查询响应的 results 条目不是对象。")
                results.append(
                    AsrResultFile(
                        subtask_status=str(item.get("subtask_status") or "").upper().strip(),
                        transcription_url=(
                            item.get("transcription_url")
                            if isinstance(item.get("transcription_url"), str)
                            else None
                        ),
                        code=_safe_message(item.get("code"), 120),
                        message=_safe_message(item.get("message")),
                    )
                )
        return AsrTaskSnapshot(
            task_id=str(output.get("task_id") or task_id),
            status=status,
            results=results,
            code=_safe_message(output.get("code"), 120),
            message=_safe_message(output.get("message")),
        )

    # ------------------------------------------------------------------ 结果下载

    def _download_http(self) -> httpx.AsyncClient:
        if self._download_client is None:
            self._download_client = httpx.AsyncClient(
                timeout=httpx.Timeout(60.0, connect=15.0),
                follow_redirects=True,
                # 与 AI 客户端一致：不偷偷读取本机代理环境，代理问题要显式暴露
                trust_env=False,
                transport=self._download_transport,
            )
        return self._download_client

    async def download_transcript(self, url: str) -> dict[str, Any]:
        if not url.lower().startswith(("http://", "https://")):
            raise ASRResponseInvalidError("Paraformer 返回的 transcription_url 不是 HTTP(S) 地址。")
        client = self._download_http()
        try:
            response = await client.get(url)
        except Exception as exc:
            raise ASRQueryError(
                f"下载 Paraformer 转写结果失败：{type(exc).__name__}: {_safe_message(exc, 200)}"
            ) from exc
        if response.status_code != 200:
            raise ASRQueryError(
                f"下载 Paraformer 转写结果失败：HTTP {response.status_code}（签名链接可能已过期）。"
            )
        if len(response.content) > _MAX_RESULT_BYTES:
            raise ASRResponseInvalidError("Paraformer 转写结果超过 64MB，拒绝解析。")
        try:
            payload = response.json()
        except ValueError as exc:
            raise ASRResponseInvalidError("Paraformer 转写结果不是合法 JSON。") from exc
        if not isinstance(payload, dict):
            raise ASRResponseInvalidError("Paraformer 转写结果顶层不是 JSON 对象。")
        return payload

    async def aclose(self) -> None:
        if self._download_client is not None:
            await self._download_client.aclose()
            self._download_client = None
        if self._client is not None:
            try:
                self._client.close()
            except Exception:  # pragma: no cover - SDK 关闭异常不影响退出
                pass
            self._client = None


# ---------------------------------------------------------------------- 错误


def _body_of(response: Any, operation: str) -> dict[str, Any]:
    try:
        body = response.json()
    except Exception as exc:
        raise ASRResponseInvalidError(
            f"Paraformer {operation}响应不是合法 JSON（HTTP {getattr(response, 'status_code', '?')}）。"
        ) from exc
    if not isinstance(body, dict):
        raise ASRResponseInvalidError(f"Paraformer {operation}响应顶层不是 JSON 对象。")
    return body


def _raise_for_status(status_code: int, body: dict[str, Any], operation: str) -> None:
    if 200 <= status_code < 300:
        return
    code = _safe_message(body.get("code"), 120)
    message = _safe_message(body.get("message"), 300)
    suffix = f"（{code}: {message}）" if code or message else ""
    if status_code in (401, 403):
        raise ASRAuthError(
            f"Paraformer {operation}鉴权失败（HTTP {status_code}）。"
            "请确认 BAILIAN_API_KEY 是华北2（北京）地域的百炼 Key，且与 BAILIAN_WORKSPACE_ID 匹配。"
            f"{suffix}"
        )
    if status_code == 429:
        raise ASRRateLimitError(
            f"Paraformer {operation}被限流（HTTP 429），请稍后重试。{suffix}"
        )
    if status_code == 408:
        raise ASRTimeoutError(f"Paraformer {operation}超时（HTTP 408）。{suffix}")
    if operation == "查询":
        raise ASRQueryError(f"Paraformer 查询失败（HTTP {status_code}）。{suffix}")
    raise ASRSubmitError(f"Paraformer 提交失败（HTTP {status_code}）。{suffix}")


def _transport_error(operation: str, exc: Exception) -> Exception:
    name = type(exc).__name__
    if "Authentication" in name or "Permission" in name:
        return ASRAuthError(
            f"Paraformer {operation}鉴权失败：请确认北京地域 API Key 与业务空间 ID。"
        )
    if "RateLimit" in name:
        return ASRRateLimitError(f"Paraformer {operation}被限流，请稍后重试。")
    if "Timeout" in name:
        return ASRTimeoutError(f"Paraformer {operation}超时。")
    return ASRQueryError(f"Paraformer {operation}网络异常：{name}: {_safe_message(exc, 200)}")


# ---------------------------------------------------------------------- 结果映射


def _ms_to_seconds(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ASRResponseInvalidError(
            f"Paraformer 结果缺少有效的时间戳 {field_name}；不会伪造时间。"
        )
    if value < 0:
        raise ASRResponseInvalidError(f"Paraformer 结果的时间戳 {field_name} 为负数。")
    return round(float(value) / 1000.0, 3)


def _speaker_of(value: Any) -> str:
    if value is None or str(value).strip() == "":
        return "speaker_1"
    text = str(value).strip()
    if text.lower().startswith("speaker"):
        return text
    return f"speaker_{text}"


def map_transcription_payload(payload: dict[str, Any]) -> Any:
    """官方结果 JSON → 前端 TranscribeResult（秒、speaker_1、完整分段）。

    关键点：
    - begin_time / end_time 是毫秒，这里转换成秒；
    - 不丢任何带文本的句子；缺少时间戳直接报错，绝不补 0；
    - 顶层 properties.original_duration_in_milliseconds 给出真实总时长。
    """
    from ..models.schemas import TranscribeResult, TranscriptSegment

    transcripts = payload.get("transcripts")
    if not isinstance(transcripts, list) or not transcripts:
        raise ASRResponseInvalidError("Paraformer 结果缺少 transcripts，无法得到转写文本。")

    properties = payload.get("properties")
    duration_ms = properties.get("original_duration_in_milliseconds") if isinstance(properties, dict) else None
    duration = 0.0
    if isinstance(duration_ms, (int, float)) and not isinstance(duration_ms, bool) and duration_ms >= 0:
        duration = round(float(duration_ms) / 1000.0, 3)

    segments: list[TranscriptSegment] = []
    texts: list[str] = []
    for index, transcript in enumerate(transcripts):
        if not isinstance(transcript, dict):
            raise ASRResponseInvalidError("Paraformer 结果的 transcripts 条目不是对象。")
        sentences = transcript.get("sentences")
        if sentences is None:
            sentences = []
        if not isinstance(sentences, list):
            raise ASRResponseInvalidError("Paraformer 结果的 sentences 不是数组。")
        sentence_texts: list[str] = []
        for sentence in sentences:
            if not isinstance(sentence, dict):
                raise ASRResponseInvalidError("Paraformer 结果的 sentences 条目不是对象。")
            text = str(sentence.get("text") or "").strip()
            if not text:
                continue
            start = _ms_to_seconds(sentence.get("begin_time"), "begin_time")
            end = _ms_to_seconds(sentence.get("end_time"), "end_time")
            if end < start:
                raise ASRResponseInvalidError(
                    f"Paraformer 结果的时间戳倒序（{start}s > {end}s），拒绝生成假数据。"
                )
            segments.append(
                TranscriptSegment(
                    start=start,
                    end=end,
                    speaker=_speaker_of(sentence.get("speaker_id")),
                    text=text,
                )
            )
            sentence_texts.append(text)
        transcript_text = str(transcript.get("text") or "").strip()
        if not sentence_texts and transcript_text:
            # 没有句子级时间戳时，用真实总时长做一个整段；不编造中间时间点。
            if duration <= 0:
                raise ASRResponseInvalidError(
                    "Paraformer 结果只有整段文本、没有句子时间戳和总时长，无法映射为分段。"
                )
            segments.append(
                TranscriptSegment(start=0.0, end=duration, speaker="speaker_1", text=transcript_text)
            )
            sentence_texts.append(transcript_text)
        if not sentence_texts and index == 0 and len(transcripts) == 1:
            # 这一段确实为空：交给下面的统一空结果判断，不在这里造文本
            continue
        texts.extend(sentence_texts)

    if not segments or not texts:
        raise ASREmptyTranscriptError(
            "Paraformer 返回成功，但转写文本为空；不会用示例文本或其他课堂内容代替。"
        )

    segments.sort(key=lambda item: (item.start, item.end))
    text = "\n".join(item.text for item in segments).strip()
    if not text:
        raise ASREmptyTranscriptError("Paraformer 转写文本为空。")
    if duration <= 0:
        duration = max(item.end for item in segments)
    return TranscribeResult(text=text, duration=duration, segments=segments)


__all__ = [
    "AsrClient",
    "AsrResultFile",
    "AsrTaskSnapshot",
    "ParaformerService",
    "map_transcription_payload",
]