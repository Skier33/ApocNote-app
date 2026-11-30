"""统一 API 异常与响应封装。

所有对外错误都是同一个信封，前端只需读 error.message：
    {"error": {"code": "...", "message": "...", "details": [...], "path": "..."}}

关键原则：**真实模型调用失败绝不降级成 Mock 数据**，
一律抛出这里的异常，让接口返回明确的状态码与原因。
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("apocnote.error")


class APIError(Exception):
    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    code: str = "internal_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: Any | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code
        self.details = details
        self.headers = headers or {}


# ------------------------------------------------------------- 配置 / 上游


class ModelOutputInvalidError(APIError):
    """模型返回了内容，但结构 / 质量不合规（各提供商共用这一基类，便于统一重试）。"""

    status_code = status.HTTP_502_BAD_GATEWAY
    code = "model_output_invalid"


class QwenNotConfiguredError(APIError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "qwen_not_configured"


class QwenAuthError(APIError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "qwen_auth_failed"


class QwenRateLimitError(APIError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "qwen_rate_limited"


class QwenTimeoutError(APIError):
    status_code = status.HTTP_504_GATEWAY_TIMEOUT
    code = "qwen_timeout"


class QwenUpstreamError(APIError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "qwen_upstream_error"


class QwenProxyError(APIError):
    """本机代理 / 目标地址配置有问题，请求根本没发到百炼。

    刻意与 qwen_upstream_error、qwen_auth_failed 分开：
    这类问题改 API Key 没用，得看 HTTP_PROXY / HTTPS_PROXY / NO_PROXY。
    """

    status_code = status.HTTP_502_BAD_GATEWAY
    code = "qwen_proxy_error"


class QwenOutputInvalidError(ModelOutputInvalidError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "qwen_output_invalid"


# ------------------------------------------------------------- DeepSeek

class DeepSeekNotConfiguredError(APIError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "deepseek_not_configured"


class DeepSeekAuthError(APIError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "deepseek_auth_failed"


class DeepSeekInsufficientBalanceError(APIError):
    """DeepSeek 返回 402：账户余额不足。改代码没用，得去充值。"""

    status_code = status.HTTP_402_PAYMENT_REQUIRED
    code = "deepseek_insufficient_balance"


class DeepSeekRateLimitError(APIError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "deepseek_rate_limited"


class DeepSeekTimeoutError(APIError):
    status_code = status.HTTP_504_GATEWAY_TIMEOUT
    code = "deepseek_timeout"


class DeepSeekUpstreamError(APIError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "deepseek_upstream_error"


class DeepSeekProxyError(APIError):
    """本机代理 / 目标地址配置有问题，请求根本没发到 DeepSeek。"""

    status_code = status.HTTP_502_BAD_GATEWAY
    code = "deepseek_proxy_error"


class DeepSeekOutputInvalidError(ModelOutputInvalidError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "deepseek_output_invalid"


class NoteQualityError(APIError):
    """模型输出通过了 JSON 解析，但内容质量不达标（缺章节 / 密度不足等）。"""

    status_code = status.HTTP_502_BAD_GATEWAY
    code = "note_quality_rejected"


class NoteNotFoundError(APIError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "note_not_found"


class InvalidNotePayloadError(APIError):
    status_code = 422
    code = "invalid_note_payload"


# ------------------------------------------------------------- OSS / ASR / 任务


class OSSNotConfiguredError(APIError):
    """OSS 配置缺失：绝不用本地目录或 Mock 冒充上传。"""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "oss_not_configured"


class OSSUploadError(APIError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "oss_upload_failed"


class ParaformerNotConfiguredError(APIError):
    """北京地域的百炼 API Key / Workspace ID 缺失。"""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "paraformer_not_configured"


class ASRSubmitError(APIError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "asr_submit_failed"


class ASRAuthError(APIError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "asr_auth_failed"


class ASRRateLimitError(APIError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "asr_rate_limited"


class ASRTimeoutError(APIError):
    status_code = status.HTTP_504_GATEWAY_TIMEOUT
    code = "asr_timeout"


class ASRTaskFailedError(APIError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "asr_task_failed"


class ASRQueryError(APIError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "asr_query_failed"


class ASRResponseInvalidError(APIError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "asr_response_invalid"


class ASREmptyTranscriptError(APIError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "asr_empty_transcript"


class UnsupportedAudioError(APIError):
    status_code = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
    code = "unsupported_audio_format"


class AudioTooLargeError(APIError):
    status_code = status.HTTP_413_CONTENT_TOO_LARGE
    code = "audio_file_too_large"


# ------------------------------------------------------------- 视频转音频


class UnsupportedVideoError(APIError):
    status_code = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
    code = "unsupported_video_format"


class VideoTooLargeError(APIError):
    status_code = status.HTTP_413_CONTENT_TOO_LARGE
    code = "video_file_too_large"


class VideoTooLongError(APIError):
    status_code = 422
    code = "video_too_long"


class FFmpegNotAvailableError(APIError):
    """部署环境没有安装 FFmpeg：视频入口明确不可用，音频入口不受影响。"""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "ffmpeg_not_available"


class FFprobeNotAvailableError(APIError):
    """部署环境没有安装 ffprobe：无法服务端核实时长，不允许放行视频任务。"""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "ffprobe_not_available"


class VideoProbeError(APIError):
    """ffprobe 无法取得有效时长（损坏 / 超时 / 空输出 / NaN 等）。

    不能把探测失败当成 0 秒放行，否则客户端声明的时长就成了唯一安全边界。
    """

    status_code = 422
    code = "video_probe_failed"


class VideoExtractError(APIError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "video_extract_failed"


class JobNotFoundError(APIError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "job_not_found"


class TranscriptNotReadyError(APIError):
    status_code = status.HTTP_409_CONFLICT
    code = "transcript_not_ready"


class JobStateError(APIError):
    status_code = status.HTTP_409_CONFLICT
    code = "job_state_invalid"


# ------------------------------------------------------------- 注册处理器


def _envelope(request: Request, code: str, message: str, details: Any = None) -> dict[str, Any]:
    body: dict[str, Any] = {"code": code, "message": message, "path": request.url.path}
    if details is not None:
        body["details"] = details
    return {"error": body}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(APIError)
    async def _api_error(request: Request, exc: APIError) -> JSONResponse:
        logger.warning("APIError %s %s -> %s %s", request.method, request.url.path, exc.code, exc.message)
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(request, exc.code, exc.message, exc.details),
            headers=exc.headers or None,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {
                "loc": [to_camel_str(p) if isinstance(p, str) else p for p in err.get("loc", [])],
                "msg": err.get("msg"),
                "type": err.get("type"),
                "input": err.get("input"),
            }
            for err in exc.errors()
        ]
        first = details[0]["msg"] if details else "请求参数校验失败"
        return JSONResponse(
            status_code=422,
            content=_envelope(
                request, "invalid_request", f"请求参数不合法：{first}", details
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(request, f"http_{exc.status_code}", str(exc.detail)),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("未处理异常 %s %s", request.method, request.url.path)
        # 异常原文可能包含服务器路径、命令行、上游响应等内部信息，只进服务端日志。
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_envelope(request, "internal_error", "服务内部错误，请稍后重试。"),
        )


def to_camel_str(name: str) -> str:
    """把校验错误里的 body.course_name 之类字段名转成前端认识的驼峰。"""
    parts = name.split("_")
    return parts[0] + "".join(word.capitalize() for word in parts[1:] if word)
