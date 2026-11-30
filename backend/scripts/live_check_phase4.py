#!/usr/bin/env python3
"""第四阶段真实云服务自检：OSS（私有 Bucket + 签名 URL）与 Paraformer（华北2 北京）。

用法：
    cd backend
    cp .env.example .env      # 填入 OSS_* 与 BAILIAN_*，API Key 必须是北京地域
    # 只检查配置 + OSS（用脚本生成的 0.2 秒静音 WAV，不打印任何密钥/签名 URL）
    python scripts/live_check_phase4.py
    # 追加真实 Paraformer 转写（必须提供一段真实课堂音频，脚本不会用假转写代替）
    python scripts/live_check_phase4.py --audio /path/to/classroom.mp3

输出（可直接写进验收报告）：
    REAL_OSS_TEST=SKIPPED|PASSED|FAILED
    REAL_PARAFORMER_TEST=SKIPPED|PASSED|FAILED

真实模型（DeepSeek / Qwen）请另跑 scripts/live_check.py，两个结果分开报告。
本脚本不会：
    - 生成或猜测任何密钥 / Workspace ID；
    - 打印 AccessKey、API Key、完整签名 URL；
    - 在未配置时假装 PASSED；
    - 用本地模拟数据替代 Paraformer 结果。
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import tempfile
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings, get_settings  # noqa: E402
from app.services.asr_pipeline import _transcription_url  # noqa: E402
from app.services.asr_service import ParaformerService, map_transcription_payload  # noqa: E402
from app.services.oss_service import (  # noqa: E402
    OssService,
    build_object_key,
    oss_region_mismatch,
)

PASSED = "PASSED"
FAILED = "FAILED"
SKIPPED = "SKIPPED"

_AUDIO_MIME = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
}


def _region_matches_endpoint(conf: Settings) -> tuple[bool, str]:
    """OSS 地域必须与 Endpoint 指向同一地域，不能跟着百炼北京走。"""
    reason = oss_region_mismatch(conf.oss_endpoint_url, conf.oss_region)
    if reason:
        return False, reason
    return True, ""


def _anonymous_object_url(bucket: object, bucket_name: str, key: str) -> str:
    """用 OSS SDK 自己的 URL 构造器生成匿名访问地址。

    不手动拼接 host：Bucket 三级域名必须先经过 OssService 的归一化，
    否则会生成 <bucket>.<bucket>.oss-... 的双 Bucket 地址。
    """
    make_url = getattr(bucket, "_make_url", None)
    if not callable(make_url):
        raise RuntimeError("OSS Bucket 缺少 _make_url，无法构造匿名访问 URL")
    return str(make_url(bucket_name, key, slash_safe=True))


def show_config(conf: Settings) -> None:
    print(f"[config] OSS_ENDPOINT     = {conf.oss_endpoint_url or '（未配置）'}")
    print(f"[config] OSS_BUCKET       = {conf.oss_bucket or '（未配置）'}")
    print(f"[config] OSS_REGION       = {conf.oss_region or '（未配置，按 Endpoint 默认）'}")
    print(
        f"[config] OSS_ACCESS_KEY   = "
        f"{conf.oss_key_fingerprint() or '（未配置）'}（sha256 前 12 位，不输出原文）"
    )
    print(f"[config] BAILIAN_REGION   = {conf.bailian_region}")
    print(f"[config] PARAFORMER_MODEL = {conf.paraformer_model}")
    print(f"[config] 请求域名          = {conf.bailian_base_url or '（未配置 BAILIAN_WORKSPACE_ID）'}")
    print(
        f"[config] BAILIAN_API_KEY  = "
        f"{conf.bailian_key_fingerprint() or '（未配置）'}（sha256 前 12 位，不输出原文）"
    )
    print(
        f"[config] 时间戳校准        = True；说话人分离 = {conf.paraformer_diarization_enabled}；"
        f"轮询间隔 = {conf.paraformer_poll_interval_seconds:.0f}s；超时 = {conf.paraformer_timeout_seconds:.0f}s"
    )


def write_silence(path: Path, seconds: float = 0.2) -> None:
    """生成一个合法 WAV，仅用于验证 OSS 上传/签名链路，不作为 ASR 通过依据。"""
    frames = int(16000 * seconds)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * frames)


async def check_oss(conf: Settings) -> str:
    if not conf.oss_configured:
        print(f"[skip] OSS 未配置，缺少：{', '.join(conf.oss_missing_env)}")
        return SKIPPED

    import httpx
    import oss2

    from app.services.oss_service import OssService as _Oss  # 与业务同一实现

    ok, reason = _region_matches_endpoint(conf)
    if not ok:
        print(f"[fail] OSS 配置：{reason}（Endpoint 与 OSS_REGION 必须同一地域）")
        return FAILED

    oss = _Oss(conf)
    key = build_object_key(".wav")
    result = PASSED
    with tempfile.TemporaryDirectory(prefix="apocnote-live-oss-") as temp_dir:
        path = Path(temp_dir) / "probe.wav"
        write_silence(path)
        try:
            bucket = oss._get_bucket()  # 自检复用业务侧归一化后的 Bucket 实例
        except Exception as exc:  # noqa: BLE001 - 配置错误要明确判失败
            print(f"[fail] OSS 配置：{type(exc).__name__}: {exc}")
            return FAILED

        # 1) Bucket 必须私有读，否则课堂录音会成为公网可下载对象
        try:
            acl = bucket.get_bucket_acl().acl
        except Exception as exc:  # noqa: BLE001
            print(f"[fail] OSS：读取 Bucket ACL 失败 {type(exc).__name__}: {exc}")
            return FAILED
        if acl != oss2.BUCKET_ACL_PRIVATE:
            print(f"[fail] OSS：Bucket ACL={acl}，必须是 private（public-read 会暴露课堂录音）")
            return FAILED
        print("[ok] OSS：Bucket ACL = private")

        uploaded = False
        try:
            # 2) 私有桶上传 + 短期签名读取
            await asyncio.to_thread(oss.upload_file, str(path), key, "audio/wav")
            uploaded = True
            url = oss.signed_url(key, min(300, conf.oss_signed_url_ttl_seconds))
            anonymous_url = _anonymous_object_url(bucket, conf.oss_bucket.strip(), key)
            async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
                response = await client.get(url)
                response.raise_for_status()
                if not response.content:
                    raise RuntimeError("签名 URL 返回空内容")
                anonymous = await client.get(anonymous_url)
            if anonymous.status_code < 400:
                raise RuntimeError(
                    f"匿名访问返回 HTTP {anonymous.status_code}，Bucket 实际不是私有读"
                )
            print(
                "[ok] OSS：上传成功；签名 URL 可读取；匿名访问被拒绝"
                f"（HTTP {anonymous.status_code}）"
            )
        except Exception as exc:  # noqa: BLE001 - 自检脚本要打印具体原因
            print(f"[fail] OSS：{type(exc).__name__}: {exc}")
            result = FAILED
        finally:
            # 3) 删除并复核：删除失败 = 留下课堂音频残片，按失败处理
            if uploaded:
                try:
                    await asyncio.to_thread(oss.delete_object, key)
                    try:
                        await asyncio.to_thread(bucket.head_object, key)
                    except (oss2.exceptions.NoSuchKey, oss2.exceptions.NotFound):
                        print("[ok] OSS：临时对象已删除（HEAD 复核为 404）")
                    else:
                        raise RuntimeError("删除后 HEAD 仍能取到对象")
                except Exception as exc:  # noqa: BLE001
                    print(
                        f"[fail] OSS：临时对象删除/复核失败 {type(exc).__name__}: {exc}；"
                        f"残留 key={key}（随机探测对象，不含课堂内容）"
                    )
                    result = FAILED
    return result


async def check_paraformer(conf: Settings, audio: Path | None) -> str:
    if not conf.bailian_configured:
        print(f"[skip] Paraformer 未配置，缺少：{', '.join(conf.bailian_missing_env)}")
        return SKIPPED
    if not conf.oss_configured:
        print("[skip] Paraformer 需要 OSS 临时对象；OSS 未配置")
        return SKIPPED
    if audio is None:
        print(
            "[skip] 未提供 --audio。真实转写必须使用真实课堂音频；"
            "脚本不会用静音 WAV 或示例文本冒充 ASR 通过。"
        )
        return SKIPPED
    if not audio.is_file():
        print(f"[fail] --audio 文件不存在：{audio}")
        return FAILED
    suffix = audio.suffix.lower()
    if suffix not in {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}:
        print(f"[fail] --audio 格式不支持：{suffix}")
        return FAILED

    oss = OssService(conf)
    asr = ParaformerService(conf)
    key = build_object_key(suffix)
    content_type = _AUDIO_MIME.get(suffix, "application/octet-stream")

    # OSS 是 Paraformer 的前置条件：上传失败时 ASR 根本没执行，不能报成「转写失败」
    try:
        await asyncio.to_thread(oss.upload_file, str(audio), key, content_type)
    except Exception as exc:  # noqa: BLE001
        print(f"[blocked] Paraformer 未执行：OSS 上传失败 {type(exc).__name__}: {exc}")
        await asr.aclose()
        return SKIPPED
    print(f"[step] 已上传真实音频到私有 OSS（{audio.stat().st_size} 字节），提交 Paraformer…")

    result = FAILED
    cleanup_ok = True
    try:
        url = oss.signed_url(key, min(900, conf.oss_signed_url_ttl_seconds))
        task_id = await asr.submit(url)
        print(f"[ok] Paraformer 已受理 task={task_id} model={asr.model} region={asr.region}")

        deadline = time.monotonic() + min(conf.paraformer_timeout_seconds, 900)
        last = ""
        while True:
            snapshot = await asr.fetch(task_id)
            if snapshot.status != last:
                print(f"[step] task={task_id} status={snapshot.status}")
                last = snapshot.status
            if snapshot.status == "SUCCEEDED":
                break
            if snapshot.status == "FAILED":
                raise RuntimeError(f"Paraformer 任务失败：{snapshot.code} {snapshot.message}".strip())
            if time.monotonic() >= deadline:
                raise TimeoutError(f"等待 Paraformer 超过 {int(conf.paraformer_timeout_seconds)} 秒")
            await asyncio.sleep(conf.paraformer_poll_interval_seconds)

        payload = await asr.download_transcript(_transcription_url(snapshot))
        transcript = map_transcription_payload(payload)
        first = transcript.segments[0] if transcript.segments else None

        # 真实转写结果检查：空文本、空分段、时间戳倒挂、说话人为空都不算通过
        if not transcript.text.strip():
            raise RuntimeError("Paraformer 返回空文字稿")
        if not transcript.segments:
            raise RuntimeError("Paraformer 没有返回任何分段")
        if transcript.duration <= 0:
            raise RuntimeError(f"转写时长非法：{transcript.duration}")
        limit = transcript.duration + 2
        for seg in transcript.segments:
            if not (0 <= seg.start <= seg.end <= limit):
                raise RuntimeError(
                    f"时间戳越界：{seg.start}-{seg.end}s（总时长 {transcript.duration}s）"
                )
            if not seg.speaker:
                raise RuntimeError("分段缺少说话人字段")
        speakers = sorted({seg.speaker for seg in transcript.segments})
        print(
            f"[ok] 真实转写：{len(transcript.text)} 字 / {len(transcript.segments)} 段 / "
            f"{transcript.duration:.1f} 秒；说话人 {len(speakers)} 个（{', '.join(speakers[:4])}）"
            + (f"；首段 {first.start:.2f}-{first.end:.2f}s {first.speaker}" if first else "")
        )
        result = PASSED
    except Exception as exc:  # noqa: BLE001
        print(f"[fail] Paraformer：{type(exc).__name__}: {exc}")
        result = FAILED
    finally:
        try:
            await asyncio.to_thread(oss.delete_object, key)
            # 复核删除结果：临时音频必须真的不在桶里
            import oss2 as _oss2

            try:
                await asyncio.to_thread(oss._get_bucket().head_object, key)
            except (_oss2.exceptions.NoSuchKey, _oss2.exceptions.NotFound):
                print("[ok] OSS：真实音频临时对象已删除（HEAD 复核为 404）")
            else:
                raise RuntimeError("删除后 HEAD 仍能取到对象")
        except Exception as exc:  # noqa: BLE001
            print(
                f"[fail] OSS：真实音频临时对象删除/复核失败 "
                f"{type(exc).__name__}: {exc}；残留 key={key}"
            )
            cleanup_ok = False
        await asr.aclose()

    if result == PASSED and not cleanup_ok:
        print("[fail] 转写成功，但临时音频未清理干净，本轮按失败处理")
        return FAILED
    return result


async def main_async(args: argparse.Namespace) -> int:
    conf = get_settings()
    print(f"[config] env_file = {conf.model_config.get('env_file')}")
    show_config(conf)

    oss_result = await check_oss(conf)
    asr_result = await check_paraformer(conf, Path(args.audio).expanduser() if args.audio else None)

    print()
    print(f"REAL_OSS_TEST={oss_result}")
    print(f"REAL_PARAFORMER_TEST={asr_result}")
    print("REAL_AI_TEST：请另跑 python scripts/live_check.py（结果单独报告）")

    if FAILED in (oss_result, asr_result):
        return 1
    if SKIPPED in (oss_result, asr_result):
        return 3
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="ApocNote 第四阶段 OSS / Paraformer 真实自检")
    parser.add_argument("--audio", help="真实课堂音频路径（用于 Paraformer 真实转写）")
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())