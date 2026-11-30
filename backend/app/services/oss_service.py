"""阿里云 OSS 私有 Bucket 访问层。

约束：
- Bucket 必须是私有读；对外只发有限期的签名 GET URL，绝不生成永久公共链接；
- AccessKey / Secret 只来自后端环境变量，本模块不打印、不返回它们；
- 对象 key 由后端随机生成，不把用户原始文件名拼进 key；
- 删除临时音频失败只记 warning，不允许把已经成功的转写改成失败。
"""

from __future__ import annotations

import logging
import re
import uuid
from typing import TYPE_CHECKING, Optional, Protocol
from urllib.parse import urlparse

import oss2

from ..config import Settings
from .errors import OSSNotConfiguredError

if TYPE_CHECKING:  # pragma: no cover
    from oss2 import Bucket

logger = logging.getLogger("apocnote.oss")

AUDIO_KEY_PREFIX = "apocnote/asr"

# 阿里云 OSS 地域域名：oss-<region>[-internal].aliyuncs.com，
# Bucket 三级域名则是 <bucket>.oss-<region>[-internal].aliyuncs.com。
_OSS_REGION_RE = re.compile(r"^oss-(?P<region>[a-z0-9][a-z0-9-]*?)(?:-internal)?$")


def _endpoint_host(endpoint: str) -> str:
    text = endpoint.strip()
    if not text:
        return ""
    if "://" not in text:
        text = "https://" + text
    return (urlparse(text).hostname or "").rstrip(".").lower()


def _endpoint_with_scheme(endpoint: str) -> str:
    text = endpoint.strip()
    if not text:
        return ""
    if "://" not in text:
        text = "https://" + text
    return text.rstrip("/")


def normalize_oss_endpoint(endpoint: str, bucket_name: str) -> str:
    """把 Bucket 三级域名归一化成 OSS SDK 需要的地域 Endpoint。

    oss2.Bucket(auth, endpoint, bucket) 会自己在 endpoint 前拼接 bucket 名：
    - 标准地域域名 https://oss-cn-beijing.aliyuncs.com 保持原样；
    - https://apocnote-2026.oss-cn-beijing.aliyuncs.com 且 OSS_BUCKET=apocnote-2026
      归一化为 https://oss-cn-beijing.aliyuncs.com；
    - 前缀与 OSS_BUCKET 不一致时抛 ValueError，绝不静默忽略；
    - 自定义域名 / 非 aliyuncs.com 域名原样返回，交给调用方按现有 CNAME 逻辑处理。

    只按 URL host 的域名结构识别，不做字符串替换；保留协议、端口与内网标记。
    """
    text = _endpoint_with_scheme(endpoint)
    if not text:
        return text

    parsed = urlparse(text)
    host = (parsed.hostname or "").rstrip(".").lower()
    labels = host.split(".")
    # 标准地域域名只有 3 段（oss-<region>.aliyuncs.com）；Bucket 三级域名至少 4 段。
    if len(labels) < 4 or labels[-2:] != ["aliyuncs", "com"]:
        return text

    region_label = labels[-3]
    if not _OSS_REGION_RE.match(region_label):
        return text

    prefix = ".".join(labels[:-3])
    if not prefix:  # 标准地域域名，不能把地域标签误当 Bucket
        return text

    expected = bucket_name.strip().rstrip(".").lower()
    if not expected or prefix != expected:
        raise ValueError(
            f"OSS_ENDPOINT 的 Bucket 前缀 {prefix!r} 与 OSS_BUCKET={bucket_name.strip()!r} 不一致；"
            "请使用地域域名 https://oss-cn-beijing.aliyuncs.com，"
            "或使用与 OSS_BUCKET 完全匹配的 Bucket 三级域名。"
        )

    netloc = ".".join(labels[-3:])
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("OSS_ENDPOINT 的端口不合法，请检查配置。") from exc
    if port is not None:
        netloc = f"{netloc}:{port}"
    return parsed._replace(netloc=netloc).geturl()


def oss_endpoint_region(endpoint: str) -> Optional[str]:
    """从 Endpoint 解析 OSS 地域。

    支持标准地域域名与 Bucket 三级域名：
    - https://oss-cn-beijing.aliyuncs.com -> cn-beijing
    - https://apocnote-2026.oss-cn-beijing.aliyuncs.com -> cn-beijing
    - http://bucket.oss-cn-shanghai-internal.aliyuncs.com -> cn-shanghai

    自定义域名 / CNAME（无法从域名判断地域）返回 None，调用方不应据此报错。
    """
    host = _endpoint_host(endpoint)
    labels = host.split(".")
    if len(labels) < 3 or labels[-2:] != ["aliyuncs", "com"]:
        return None
    match = _OSS_REGION_RE.match(labels[-3])
    return match.group("region") if match else None


def oss_region_mismatch(endpoint: str, region: str) -> Optional[str]:
    """配置不一致时返回可读原因；未配置、自定义域名或一致时返回 None。"""
    expected = region.strip().lower()
    if not expected or not endpoint.strip():
        return None
    actual = oss_endpoint_region(endpoint)
    if actual is None or actual == expected:
        return None
    return (
        f"OSS_REGION={expected} 与 Endpoint={_endpoint_host(endpoint)} 不一致"
        f"（Endpoint 指向 {actual}）"
    )


class OssClient(Protocol):
    """后台流水线依赖的最小接口，测试可注入内存实现。"""

    def upload_file(self, local_path: str, object_key: str, content_type: str) -> None: ...

    def signed_url(self, object_key: str, expires_seconds: int) -> str: ...

    def delete_object(self, object_key: str) -> None: ...


def build_object_key(extension: str) -> str:
    """随机、安全、不可猜测的 key；只保留经过白名单校验的扩展名。"""
    suffix = extension.lower() if extension.startswith(".") else f".{extension.lower()}"
    return f"{AUDIO_KEY_PREFIX}/{uuid.uuid4().hex}{suffix}"


class OssService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._bucket: Optional["Bucket"] = None

    # ------------------------------------------------------------------ 配置

    def require_configured(self) -> None:
        missing = self.settings.oss_missing_env
        if missing:
            raise OSSNotConfiguredError(
                "OSS 未配置，无法上传课堂音频（不会退回到本地假上传）。"
                f"请在 backend/.env 填写：{', '.join(missing)}。"
                "Bucket 必须是私有读；OSS_ENDPOINT / OSS_REGION 按 Bucket 实际地域填写，"
                "不要因为百炼在北京就擅自改 OSS 地域。"
            )

    def _get_bucket(self) -> "Bucket":
        self.require_configured()
        if self._bucket is None:
            auth = oss2.Auth(
                self.settings.oss_access_key_id.strip(),
                self.settings.oss_access_key_secret.strip(),
            )
            kwargs: dict[str, object] = {}
            region = self.settings.oss_region.strip()
            if region:
                # 地域单独配置：只影响 OSS 签名，不跟随 BAILIAN_REGION
                kwargs["region"] = region
            endpoint = normalize_oss_endpoint(
                self.settings.oss_endpoint_url,
                self.settings.oss_bucket.strip(),
            )
            mismatch = oss_region_mismatch(endpoint, region)
            if mismatch:
                raise ValueError(f"{mismatch}；请修正 OSS_ENDPOINT / OSS_REGION。")
            self._bucket = oss2.Bucket(
                auth,
                endpoint,
                self.settings.oss_bucket.strip(),
                **kwargs,  # type: ignore[arg-type]
            )
        return self._bucket

    # ------------------------------------------------------------------ 操作

    def upload_file(self, local_path: str, object_key: str, content_type: str) -> None:
        headers = {"Content-Type": content_type} if content_type else None
        self._get_bucket().put_object_from_file(object_key, local_path, headers=headers)

    def signed_url(self, object_key: str, expires_seconds: int) -> str:
        # slash_safe=True：签名计算与对象 key 中的 / 兼容
        return self._get_bucket().sign_url("GET", object_key, expires_seconds, slash_safe=True)

    def delete_object(self, object_key: str) -> None:
        self._get_bucket().delete_object(object_key)


def cleanup_object(oss: OssClient, object_key: str, job_id: str) -> None:
    """尽力删除临时音频；失败只记日志，不影响转写/笔记结果。"""
    if not object_key:
        return
    try:
        oss.delete_object(object_key)
        logger.info("临时音频已从 OSS 删除 job=%s", job_id)
    except Exception as exc:  # pragma: no cover - 真实网络异常路径
        logger.warning(
            "临时音频删除失败（任务结果不受影响）job=%s error=%s: %s",
            job_id,
            type(exc).__name__,
            exc,
        )


__all__ = [
    "OssClient",
    "OssService",
    "build_object_key",
    "cleanup_object",
    "normalize_oss_endpoint",
    "oss_endpoint_region",
    "oss_region_mismatch",
]