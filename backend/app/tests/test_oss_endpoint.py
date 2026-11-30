"""OSS_ENDPOINT / OSS_REGION 一致性与 SDK URL 构造（Final 阶段）。

旧实现用 `host.startswith("oss-<region>")` 判断，会把合法的
`<bucket>.oss-cn-beijing.aliyuncs.com` 误判为不一致；同时把 Bucket 三级域名
直接交给 oss2.Bucket 会生成 `<bucket>.<bucket>.oss-...` 的双 Bucket URL。
这里锁住地域解析、Endpoint 归一化、SDK `_make_url()` 的真实 host，以及自检匿名 URL。
"""

from __future__ import annotations

from urllib.parse import urlparse

import pytest

from app.config import Settings
from app.services.oss_service import (
    OssService,
    normalize_oss_endpoint,
    oss_endpoint_region,
    oss_region_mismatch,
)


def _settings(endpoint: str, bucket: str, region: str = "cn-beijing") -> Settings:
    """显式关闭 .env 读取，测试只使用假值，不接触本机真实配置。"""
    return Settings(
        _env_file=None,
        oss_access_key_id="fake-id",
        oss_access_key_secret="fake-secret",
        oss_endpoint=endpoint,
        oss_bucket=bucket,
        oss_region=region,
    )


@pytest.mark.parametrize(
    ("endpoint", "region"),
    [
        ("https://oss-cn-beijing.aliyuncs.com", "cn-beijing"),
        ("https://apocnote-2026.oss-cn-beijing.aliyuncs.com", "cn-beijing"),
        ("http://apocnote-private.oss-cn-beijing-internal.aliyuncs.com", "cn-beijing"),
        ("oss-cn-beijing.aliyuncs.com", "cn-beijing"),
        ("https://OSS-CN-BEIJING.aliyuncs.com", "CN-BEIJING"),
    ],
)
def test_beijing_endpoints_are_accepted(endpoint: str, region: str) -> None:
    assert oss_endpoint_region(endpoint) == "cn-beijing"
    assert oss_region_mismatch(endpoint, region) is None


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://oss-cn-shanghai.aliyuncs.com",
        "https://apocnote-2026.oss-cn-shanghai.aliyuncs.com",
        "https://apocnote-2026.oss-cn-shanghai-internal.aliyuncs.com",
    ],
)
def test_shanghai_endpoint_is_rejected_for_beijing_region(endpoint: str) -> None:
    reason = oss_region_mismatch(endpoint, "cn-beijing")
    assert reason is not None
    assert "OSS_REGION=cn-beijing" in reason
    assert "cn-shanghai" in reason


def test_bucket_domain_is_not_misclassified() -> None:
    """回归：Bucket 三级域名合法，不能因为不以 oss- 开头就失败。"""
    from scripts.live_check_phase4 import _region_matches_endpoint

    settings = Settings(
        oss_endpoint="https://apocnote-2026.oss-cn-beijing.aliyuncs.com",
        oss_region="cn-beijing",
    )
    assert _region_matches_endpoint(settings) == (True, "")


def test_live_check_rejects_shanghai_endpoint() -> None:
    from scripts.live_check_phase4 import _region_matches_endpoint

    settings = Settings(
        oss_endpoint="https://apocnote-2026.oss-cn-shanghai.aliyuncs.com",
        oss_region="cn-beijing",
    )
    ok, reason = _region_matches_endpoint(settings)
    assert ok is False
    assert "cn-shanghai" in reason


def test_blank_region_or_endpoint_skips_the_check() -> None:
    assert oss_region_mismatch("https://oss-cn-shanghai.aliyuncs.com", "") is None
    assert oss_region_mismatch("", "cn-beijing") is None
    assert oss_endpoint_region("") is None


def test_custom_domain_is_not_guessed() -> None:
    """CNAME / 自定义域名无法从域名判断地域，不能据此报错。"""
    assert oss_endpoint_region("https://files.example.com") is None
    assert oss_region_mismatch("https://files.example.com", "cn-beijing") is None


def test_non_aliyun_lookalike_domain_is_not_treated_as_oss() -> None:
    assert oss_endpoint_region("https://oss-cn-beijing.aliyuncs.com.evil.test") is None
    assert oss_region_mismatch("https://oss-cn-beijing.aliyuncs.com.evil.test", "cn-shanghai") is None


# ---------------------------------------------------------------- 归一化


@pytest.mark.parametrize(
    ("endpoint", "expected"),
    [
        ("https://oss-cn-beijing.aliyuncs.com", "https://oss-cn-beijing.aliyuncs.com"),
        ("http://oss-cn-beijing-internal.aliyuncs.com", "http://oss-cn-beijing-internal.aliyuncs.com"),
        ("oss-cn-beijing.aliyuncs.com", "https://oss-cn-beijing.aliyuncs.com"),
    ],
)
def test_normalize_keeps_standard_region_endpoint(endpoint: str, expected: str) -> None:
    assert normalize_oss_endpoint(endpoint, "apocnote-2026") == expected


@pytest.mark.parametrize(
    ("endpoint", "expected"),
    [
        (
            "https://apocnote-2026.oss-cn-beijing.aliyuncs.com",
            "https://oss-cn-beijing.aliyuncs.com",
        ),
        (
            "http://apocnote-2026.oss-cn-beijing-internal.aliyuncs.com",
            "http://oss-cn-beijing-internal.aliyuncs.com",
        ),
        (
            "apocnote-2026.oss-cn-beijing.aliyuncs.com",
            "https://oss-cn-beijing.aliyuncs.com",
        ),
        (
            "https://APOCNOTE-2026.OSS-CN-BEIJING.ALIYUNCS.COM",
            "https://oss-cn-beijing.aliyuncs.com",
        ),
    ],
)
def test_normalize_strips_matching_bucket_prefix(endpoint: str, expected: str) -> None:
    assert normalize_oss_endpoint(endpoint, "apocnote-2026") == expected


def test_normalize_rejects_mismatched_bucket_prefix() -> None:
    with pytest.raises(ValueError, match="OSS_BUCKET"):
        normalize_oss_endpoint(
            "https://other-bucket.oss-cn-beijing.aliyuncs.com",
            "apocnote-2026",
        )


def test_normalize_leaves_custom_domain_unchanged() -> None:
    assert (
        normalize_oss_endpoint("https://files.example.com", "apocnote-2026")
        == "https://files.example.com"
    )
    assert (
        normalize_oss_endpoint("https://oss-cn-beijing.aliyuncs.com.evil.test", "apocnote-2026")
        == "https://oss-cn-beijing.aliyuncs.com.evil.test"
    )


# ---------------------------------------------------------------- 真实 SDK URL


def test_sdk_url_for_standard_endpoint_has_single_bucket() -> None:
    bucket = OssService(_settings("https://oss-cn-beijing.aliyuncs.com", "apocnote-2026"))._get_bucket()
    url = bucket._make_url("apocnote-2026", "apocnote/asr/probe.wav")
    parsed = urlparse(url)

    assert parsed.scheme == "https"
    assert parsed.hostname == "apocnote-2026.oss-cn-beijing.aliyuncs.com"
    assert "apocnote-2026.apocnote-2026" not in url


def test_sdk_url_for_bucket_domain_has_no_double_bucket() -> None:
    """P0 回归：Bucket 三级域名交给 oss2 后不能再拼一次 Bucket。"""
    bucket = OssService(
        _settings("https://apocnote-2026.oss-cn-beijing.aliyuncs.com", "apocnote-2026")
    )._get_bucket()
    url = bucket._make_url("apocnote-2026", "apocnote/asr/probe.wav")
    parsed = urlparse(url)

    assert parsed.hostname == "apocnote-2026.oss-cn-beijing.aliyuncs.com"
    assert "apocnote-2026.apocnote-2026" not in url


def test_sdk_url_for_internal_bucket_domain_preserves_http_and_host() -> None:
    bucket = OssService(
        _settings("http://apocnote-2026.oss-cn-beijing-internal.aliyuncs.com", "apocnote-2026")
    )._get_bucket()
    url = bucket._make_url("apocnote-2026", "apocnote/asr/probe.wav")
    parsed = urlparse(url)

    assert parsed.scheme == "http"
    assert parsed.hostname == "apocnote-2026.oss-cn-beijing-internal.aliyuncs.com"
    assert "apocnote-2026.apocnote-2026" not in url


def test_sdk_bucket_rejects_mismatched_bucket_prefix() -> None:
    service = OssService(
        _settings("https://other-bucket.oss-cn-beijing.aliyuncs.com", "apocnote-2026")
    )
    with pytest.raises(ValueError, match="不一致"):
        service._get_bucket()


def test_sdk_bucket_rejects_region_mismatch() -> None:
    service = OssService(_settings("https://oss-cn-shanghai.aliyuncs.com", "apocnote-2026"))
    with pytest.raises(ValueError, match="cn-shanghai"):
        service._get_bucket()


def test_live_check_anonymous_url_uses_sdk_make_url() -> None:
    from scripts.live_check_phase4 import _anonymous_object_url

    bucket = OssService(
        _settings("https://apocnote-2026.oss-cn-beijing.aliyuncs.com", "apocnote-2026")
    )._get_bucket()
    url = _anonymous_object_url(bucket, "apocnote-2026", "apocnote/asr/probe.wav")
    parsed = urlparse(url)

    assert parsed.hostname == "apocnote-2026.oss-cn-beijing.aliyuncs.com"
    assert "apocnote-2026.apocnote-2026" not in url


def test_live_check_anonymous_url_fake_bucket_contract() -> None:
    """辅助函数只依赖 Bucket._make_url，Fake Bucket 也能验证参数契约。"""
    from scripts.live_check_phase4 import _anonymous_object_url

    class FakeBucket:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str, bool]] = []

        def _make_url(self, bucket_name: str, key: str, slash_safe: bool = False) -> str:
            self.calls.append((bucket_name, key, slash_safe))
            return f"https://{bucket_name}.oss-cn-beijing.aliyuncs.com/{key}"

    fake = FakeBucket()
    url = _anonymous_object_url(fake, "apocnote-2026", "apocnote/asr/probe.wav")

    assert fake.calls == [("apocnote-2026", "apocnote/asr/probe.wav", True)]
    assert urlparse(url).hostname == "apocnote-2026.oss-cn-beijing.aliyuncs.com"

