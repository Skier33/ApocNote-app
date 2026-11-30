"""运行期配置。

所有敏感信息（DASHSCOPE_API_KEY / DEEPSEEK_API_KEY）只能来自环境变量或 backend/.env，
绝不写进源码，也不会出现在任何接口响应里。

AI 提供商由 AI_PROVIDER 选择（qwen | deepseek）：
- 默认 qwen，保持第二阶段已部署环境的行为不变；
- 切到 deepseek 只需要 AI_PROVIDER=deepseek + DEEPSEEK_API_KEY，其余默认值都可用。
"""

from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated, List, Literal, Optional

from pydantic import Field, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# backend/ 目录：.env、SQLite 数据文件都相对它放置
BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = BACKEND_DIR / "data" / "apocnote.db"

# 与 DeepSeek 官方文档核对过的默认值（2026-11）：
#   base_url: https://api.deepseek.com（OpenAI 兼容端点 /chat/completions）
#   model:    deepseek-flash（官方通用对话模型；deepseek-chat / deepseek-reasoner 已于 2026-07-24 下线）
DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEFAULT_DEEPSEEK_MODEL = "deepseek-flash"

# 与阿里云百炼「录音文件识别（Paraformer）华北2（北京）」官方文档核对（2026-11）：
#   地域固定 cn-beijing；业务空间专属域名 https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com
#   模型默认 paraformer-v2；音频上限 2 GB / 12 小时
BAILIAN_REGION = "cn-beijing"
DEFAULT_PARAFORMER_MODEL = "paraformer-v2"
PARAFORMER_MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024  # 2 GB
PARAFORMER_MAX_AUDIO_SECONDS = 12 * 60 * 60  # 12 小时
_WORKSPACE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
DEFAULT_LANGUAGE_HINTS = ["zh", "en"]


def _parse_string_list(value: object, env_name: str, defaults: List[str]) -> List[str]:
    """把环境变量解析成字符串列表。

    pydantic-settings 默认会先对 List 字段做 JSON 解码，导致 `.env` 里的
    `CORS_ORIGINS=a,b` 直接抛 SettingsError。两个列表字段都用 NoDecode，
    在这里统一处理「逗号分隔」「JSON 数组」「空值回落默认值」三种写法。
    """
    if value is None:
        return list(defaults)

    if isinstance(value, str):
        text = value.strip()
        if not text:
            return list(defaults)
        if text.startswith("["):
            try:
                decoded = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"{env_name} 的 JSON 数组格式不合法（{exc.msg}）。"
                    "可以写成逗号分隔，例如：a,b；或标准 JSON 数组，例如：[\"a\", \"b\"]。"
                ) from exc
            if not isinstance(decoded, list):
                raise ValueError(
                    f"{env_name} 如果使用 JSON 写法，必须是字符串数组，例如：[\"a\", \"b\"]。"
                )
            items: List[object] = decoded
        else:
            items = text.split(",")
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        raise ValueError(
            f"{env_name} 只支持逗号分隔字符串或 JSON 字符串数组，当前类型是 {type(value).__name__}。"
        )

    result: List[str] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, str):
            raise ValueError(
                f"{env_name} 的每一项都必须是字符串，当前出现了 {type(item).__name__}（{item!r}）。"
            )
        entry = item.strip()
        if entry and entry not in seen:
            seen.add(entry)
            result.append(entry)

    return result or list(defaults)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---------------- 服务 ----------------
    app_name: str = "ApocNote Backend"
    app_version: str = "0.4.0"
    api_prefix: str = "/api/v1"
    host: str = "0.0.0.0"
    port: int = 8000
    # 支持 JSON 数组，也支持 "a,b" 逗号分隔写法；空值回落安全默认值（仅本机开发地址）
    cors_origins: Annotated[List[str], NoDecode] = list(DEFAULT_CORS_ORIGINS)

    # ---------------- 存储 ----------------
    # 默认落在 backend/data/apocnote.db（已被 .gitignore 排除，不要提交）
    database_url: str = f"sqlite:///{DEFAULT_DB_PATH}"

    # ---------------- AI 提供商 ----------------
    # qwen（默认，保持第二阶段行为）| deepseek
    ai_provider: Literal["qwen", "deepseek"] = "qwen"

    # ---------------- 阿里云百炼 / 通义千问 ----------------
    # 只从环境变量读取：DASHSCOPE_API_KEY / DASHSCOPE_BASE_URL / QWEN_MODEL
    dashscope_api_key: str = ""
    dashscope_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    qwen_model: str = "qwen-plus"
    qwen_timeout_seconds: float = 120.0
    qwen_temperature: float = 0.3
    qwen_max_tokens: int = 8000
    # 模型输出不是合法 JSON / 未通过校验时，允许「纠错重试」的次数
    qwen_repair_retries: int = 1

    # ---------------- DeepSeek ----------------
    # 只从环境变量读取：DEEPSEEK_API_KEY / DEEPSEEK_BASE_URL / DEEPSEEK_MODEL
    deepseek_api_key: str = ""
    deepseek_base_url: str = DEFAULT_DEEPSEEK_BASE_URL
    deepseek_model: str = DEFAULT_DEEPSEEK_MODEL
    deepseek_timeout_seconds: float = 120.0
    deepseek_temperature: float = 0.3
    deepseek_max_tokens: int = 8000
    # 结构化抽取默认关掉思考模式：更快、更省 token，temperature 也才生效。
    # 需要更强推理时可设 DEEPSEEK_THINKING=enabled（max_tokens 建议同步调大）。
    deepseek_thinking: Literal["enabled", "disabled"] = "disabled"
    deepseek_repair_retries: int = 1

    # ---------------- 阿里云 OSS（课堂音频临时存放） ----------------
    # 只从环境变量读取；Bucket 必须是私有读。AccessKey 只进后端进程，绝不出现在响应 / 日志 / 前端。
    oss_access_key_id: str = ""
    oss_access_key_secret: str = ""
    # 例如 https://oss-cn-beijing.aliyuncs.com（对象存储地域单独配置，不跟随百炼地域自动改动）
    oss_endpoint: str = ""
    oss_bucket: str = ""
    oss_region: str = ""
    # 临时签名 URL 有效期（秒）。Paraformer 提交后需要能下载音频；过期即失效。
    oss_signed_url_ttl_seconds: int = Field(default=900, ge=60, le=86400)

    # ---------------- 阿里云百炼 Paraformer（华北2 北京） ----------------
    # 与 DeepSeek / 通义千问的密钥分开：ASR 只使用北京地域的百炼 API Key。
    bailian_api_key: str = ""
    # 百炼控制台 → 业务空间详情里的 Workspace ID，不允许猜测或使用示例值。
    bailian_workspace_id: str = ""
    # 项目只支持华北2（北京）；填其他地域会在启动时明确报错，避免误调其他地域地址。
    bailian_region: str = BAILIAN_REGION
    paraformer_model: str = DEFAULT_PARAFORMER_MODEL
    paraformer_timeout_seconds: float = Field(default=1800.0, ge=60, le=43200)
    # 轮询间隔不得低于 2 秒，避免对百炼造成高频请求
    paraformer_poll_interval_seconds: float = Field(default=5.0, ge=2, le=60)
    # 仅 paraformer-v2 支持多语言提示；默认中英混合课堂（支持逗号分隔或 JSON 数组）
    paraformer_language_hints: Annotated[List[str], NoDecode] = Field(
        default_factory=lambda: list(DEFAULT_LANGUAGE_HINTS)
    )
    # 区分教师/学生发言需要开启说话人分离（仅单声道有效）
    paraformer_diarization_enabled: bool = True
    paraformer_speaker_count: Optional[int] = Field(default=None, ge=2, le=100)

    # ---------------- 视频转音频（FFmpeg，可选依赖） ----------------
    # 只做音轨提取，不做画面理解 / OCR。FFmpeg 是系统依赖，pip 不会自动安装。
    ffmpeg_path: str = "ffmpeg"
    video_max_file_mb: int = Field(default=1024, ge=1, le=4096)
    video_max_duration_seconds: int = Field(default=4 * 60 * 60, ge=60, le=12 * 60 * 60)
    video_ffmpeg_timeout_seconds: float = Field(default=600.0, ge=30, le=3600)

    # 送进模型的转录文本上限，超出则截断并在日志里说明
    max_transcript_chars: int = 24000
    log_level: str = "INFO"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        return _parse_string_list(value, "CORS_ORIGINS", DEFAULT_CORS_ORIGINS)

    @field_validator("paraformer_language_hints", mode="before")
    @classmethod
    def _split_language_hints(cls, value: object) -> object:
        return _parse_string_list(value, "PARAFORMER_LANGUAGE_HINTS", DEFAULT_LANGUAGE_HINTS)

    @field_validator("bailian_region", mode="before")
    @classmethod
    def _beijing_only(cls, value: object) -> str:
        text = str(value or "").strip() or BAILIAN_REGION
        if text != BAILIAN_REGION:
            raise ValueError(
                "ApocNote 的 Paraformer 只支持华北2（北京）cn-beijing。"
                "请把 BAILIAN_REGION 设为 cn-beijing，并使用该地域的百炼 API Key 与业务空间。"
            )
        return BAILIAN_REGION

    @field_validator("bailian_workspace_id")
    @classmethod
    def _valid_workspace_id(cls, value: str) -> str:
        text = value.strip()
        if text and not _WORKSPACE_RE.match(text):
            raise ValueError(
                "BAILIAN_WORKSPACE_ID 格式不合法：只能包含字母、数字、下划线和短横线，"
                "请从百炼控制台「业务空间详情」复制实际 Workspace ID，不要自行编造。"
            )
        return text

    @field_validator("paraformer_model", mode="before")
    @classmethod
    def _paraformer_default(cls, value: object) -> str:
        return str(value or "").strip() or DEFAULT_PARAFORMER_MODEL

    @field_validator("deepseek_base_url", "deepseek_model", mode="before")
    @classmethod
    def _deepseek_defaults(cls, value: object, info: ValidationInfo) -> str:
        """`.env.example` 里留空（DEEPSEEK_MODEL=）时回落到官方默认值，而不是发出空模型名。"""
        text = str(value or "").strip()
        field = info.field_name
        if text:
            return text.rstrip("/") if field == "deepseek_base_url" else text
        return DEFAULT_DEEPSEEK_BASE_URL if field == "deepseek_base_url" else DEFAULT_DEEPSEEK_MODEL

    @property
    def qwen_configured(self) -> bool:
        return bool(self.dashscope_api_key.strip())

    @property
    def chat_completions_url(self) -> str:
        return self.dashscope_base_url.rstrip("/") + "/chat/completions"

    def qwen_key_fingerprint(self) -> Optional[str]:
        """密钥指纹，仅用于「确认后端读到的是哪一把 key」，不可逆、不外泄原文。"""
        return _fingerprint(self.dashscope_api_key)

    @property
    def deepseek_configured(self) -> bool:
        return bool(self.deepseek_api_key.strip())

    @property
    def deepseek_chat_completions_url(self) -> str:
        return self.deepseek_base_url.rstrip("/") + "/chat/completions"

    def deepseek_key_fingerprint(self) -> Optional[str]:
        return _fingerprint(self.deepseek_api_key)

    # ---------------- OSS ----------------

    @property
    def oss_missing_env(self) -> List[str]:
        """只返回缺少的变量名，绝不返回任何值。"""
        required = {
            "OSS_ACCESS_KEY_ID": self.oss_access_key_id,
            "OSS_ACCESS_KEY_SECRET": self.oss_access_key_secret,
            "OSS_ENDPOINT": self.oss_endpoint,
            "OSS_BUCKET": self.oss_bucket,
        }
        return [name for name, value in required.items() if not value.strip()]

    @property
    def oss_configured(self) -> bool:
        return not self.oss_missing_env

    @property
    def oss_endpoint_url(self) -> str:
        endpoint = self.oss_endpoint.strip().rstrip("/")
        if endpoint and not endpoint.startswith(("http://", "https://")):
            endpoint = "https://" + endpoint
        return endpoint

    def oss_key_fingerprint(self) -> Optional[str]:
        return _fingerprint(self.oss_access_key_id)

    # ---------------- 百炼 Paraformer（北京） ----------------

    @property
    def bailian_missing_env(self) -> List[str]:
        required = {
            "BAILIAN_API_KEY": self.bailian_api_key,
            "BAILIAN_WORKSPACE_ID": self.bailian_workspace_id,
        }
        return [name for name, value in required.items() if not value.strip()]

    @property
    def bailian_configured(self) -> bool:
        return not self.bailian_missing_env

    @property
    def bailian_base_url(self) -> str:
        """官方推荐的北京业务空间专属域名（未配置 Workspace 时返回空串）。"""
        workspace = self.bailian_workspace_id.strip()
        if not workspace:
            return ""
        return f"https://{workspace}.{BAILIAN_REGION}.maas.aliyuncs.com"

    @property
    def asr_configured(self) -> bool:
        """真实 ASR 需要 OSS 临时存放 + 北京百炼密钥 + 业务空间，缺一不可。"""
        return self.oss_configured and self.bailian_configured

    def bailian_key_fingerprint(self) -> Optional[str]:
        return _fingerprint(self.bailian_api_key)

    # ---------------- 视频转音频 ----------------

    @property
    def video_max_file_bytes(self) -> int:
        return self.video_max_file_mb * 1024 * 1024

    @property
    def video_tools_available(self) -> bool:
        """视频入口要求 FFmpeg 与 ffprobe 同时可用；音频入口不依赖它们。"""
        from .services.video_service import video_tools_available

        return video_tools_available(self.ffmpeg_path)

    # ---------------- 当前生效的提供商 ----------------

    @property
    def ai_configured(self) -> bool:
        return self.deepseek_configured if self.ai_provider == "deepseek" else self.qwen_configured

    @property
    def ai_model(self) -> str:
        return self.deepseek_model if self.ai_provider == "deepseek" else self.qwen_model

    @property
    def ai_base_url(self) -> str:
        return self.deepseek_base_url if self.ai_provider == "deepseek" else self.dashscope_base_url

    def ai_key_fingerprint(self) -> Optional[str]:
        if self.ai_provider == "deepseek":
            return self.deepseek_key_fingerprint()
        return self.qwen_key_fingerprint()

    @property
    def ai_key_env_name(self) -> str:
        return "DEEPSEEK_API_KEY" if self.ai_provider == "deepseek" else "DASHSCOPE_API_KEY"


def _fingerprint(key: str) -> Optional[str]:
    key = key.strip()
    if not key:
        return None
    return "sha256:" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
