"""视频模块 MVP：FFmpeg 音轨提取 + 复用 ASR / 笔记链路。

覆盖：
- 格式 / MIME / 大小 / 时长校验（含声明值与实际值）；
- 真实 FFmpeg 提取（本机未安装时自动跳过）与「视频无音轨」失败；
- FFmpeg 缺失 / 超时 / 无输出时明确失败，不伪造成功；
- POST /asr/video 成功复用 run_asr_job：OSS 只收到 WAV，任务进入 generating_note；
- 失败、超时、非法输入后临时文件清理；
- 重启恢复：extracting_audio 属于进行中状态，重启后明确 failed。
"""

from __future__ import annotations

import asyncio
import io
import json
import ntpath
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

import pytest
from fastapi import BackgroundTasks
from fastapi.testclient import TestClient
from sqlalchemy import select
from starlette.datastructures import Headers, UploadFile

from app.database import Database
from app.main import create_app
from app.models.db import JobRecord
from app.routers import video as video_router_module
from app.services import job_repository, video_service
from app.services.errors import (
    FFmpegNotAvailableError,
    FFprobeNotAvailableError,
    UnsupportedVideoError,
    VideoExtractError,
    VideoProbeError,
    VideoTooLargeError,
    VideoTooLongError,
)
from app.tests.test_phase4_asr import ASR_ENV, FakeAsr, FakeOss, make_asr_client

VIDEO_BYTES = b"\x00\x00\x00\x18ftypmp42-fake-video-bytes"
HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
requires_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="本机未安装 FFmpeg / ffprobe")
# Windows 上 FFmpeg / ffprobe 必须是 .exe；其他平台沿用无扩展名。
TOOL_SUFFIX = ".exe" if os.name == "nt" else ""


# ------------------------------------------------------------------ 工具


def post_video(
    client: TestClient,
    *,
    name: str = "课堂录像.mp4",
    content: bytes = VIDEO_BYTES,
    mime: str = "video/mp4",
    meta: Optional[dict[str, Any]] = None,
    hint: str = "zh-CN:高等数学",
):
    payload = (
        meta
        if meta is not None
        else {
            "name": name,
            "size": len(content),
            "type": mime,
            "kind": "video",
            "duration": 12.5,
        }
    )
    return client.post(
        "/api/v1/asr/video",
        files={"file": (name, content, mime)},
        data={"meta": json.dumps(payload, ensure_ascii=False), "hint": hint},
    )


@pytest.fixture
def temp_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """把临时目录指向测试目录，便于断言视频 / WAV 临时文件已清理。"""
    root = tmp_path / "tmp-root"
    root.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(root))
    return root


@pytest.fixture(autouse=True)
def _extract_semaphore_released() -> Any:
    """回归：每个视频测试结束后，提取信号量必须完全释放。

    干净副本全量挂起的根因候选之一是「上一个后台任务仍持有信号量 / 未真正
    结束」，导致下一个提取在 ``async with _EXTRACT_SEMAPHORE`` 处永久等待。
    这里在每个测试 teardown 时断言所有事件循环上的信号量都已回到满额，
    把这类隔离泄漏在测试内暴露成失败，而不是让它拖死整轮全量测试。
    """
    yield
    semaphore = video_service._EXTRACT_SEMAPHORE
    for loop, lock in list(semaphore._locks.items()):
        assert lock._value == semaphore._limit, (
            "视频提取信号量在测试结束后仍被持有（后台任务泄漏），"
            f"loop_closed={loop.is_closed()} value={lock._value}"
        )


def leftover_files(root: Path, job_id: str) -> list[Path]:
    return sorted((root / "apocnote-video").glob(f"{job_id}-*"))


def leftover_video_files(root: Path) -> list[Path]:
    directory = root / "apocnote-video"
    return sorted(directory.glob("*")) if directory.is_dir() else []


def all_jobs(db: Database) -> list[JobRecord]:
    with db.session_factory() as session:
        return list(session.scalars(select(JobRecord)).all())


def make_direct_video_request(settings_factory, oss, asr, **overrides: Any):
    """直接调用路由函数（不经 HTTP），便于对请求任务做取消。

    返回 (request, db, conf)；request.app.state 与真实应用同构。
    """
    conf = settings_factory(**{**ASR_ENV, **overrides})
    db = Database(conf.database_url)
    db.create_all()
    state = SimpleNamespace(settings=conf, oss=oss, asr=asr, db=db)
    return SimpleNamespace(app=SimpleNamespace(state=state)), db, conf


def video_upload_file(name: str = "课堂录像.mp4", content: bytes = VIDEO_BYTES) -> UploadFile:
    return UploadFile(
        file=io.BytesIO(content),
        filename=name,
        headers=Headers({"content-type": "video/mp4"}),
    )


def video_meta(content: bytes = VIDEO_BYTES, duration: float = 12.5) -> str:
    payload = {
        "name": "课堂录像.mp4",
        "size": len(content),
        "type": "video/mp4",
        "kind": "video",
        "duration": duration,
    }
    return json.dumps(payload, ensure_ascii=False)


async def wait_until_event(event: threading.Event, *, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not event.is_set():
        if time.monotonic() > deadline:
            raise AssertionError("等待后台线程启动超时")
        await asyncio.sleep(0.01)


async def fake_extract_writes_wav(video_path: str, output_path: str, **_: Any) -> None:
    assert Path(video_path).exists(), "后台任务开始时视频临时文件应仍在"
    assert Path(output_path).exists(), "输出占位文件应在提取期间存在（权限 0600）"
    Path(output_path).write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt -fake-pcm-audio")


class FakeProcess:
    """模拟 asyncio 子进程；用于超时 / 取消 / 非零退出的确定性测试。"""

    def __init__(self, *, returncode: int = 0, stderr: bytes = b"", hang: bool = False) -> None:
        self.returncode = None if hang else returncode
        self._stderr = stderr
        self._hang = hang
        self.terminated = False
        self.killed = False
        self.waited = False

    async def communicate(self) -> tuple[bytes, bytes]:
        if self._hang:
            await asyncio.sleep(3600)
        return b"", self._stderr

    def terminate(self) -> None:
        self.terminated = True
        if self.returncode is None:
            self.returncode = -15

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9

    async def wait(self) -> int:
        self.waited = True
        if self.returncode is None:
            await asyncio.sleep(3600)
        return self.returncode


def patch_ffmpeg_process(monkeypatch: pytest.MonkeyPatch, proc: FakeProcess) -> list[tuple[str, ...]]:
    """绕过真实可执行文件检查，让 extract_audio 使用 FakeProcess。"""
    calls: list[tuple[str, ...]] = []

    monkeypatch.setattr(video_service, "_resolve_executable", lambda _path: "/fake/ffmpeg")

    async def fake_create(*args: str, **_kwargs: Any) -> FakeProcess:
        calls.append(tuple(args))
        return proc

    monkeypatch.setattr(video_service.asyncio, "create_subprocess_exec", fake_create)
    return calls


# ------------------------------------------------------------------ 校验


def test_validate_video_accepts_supported_containers(settings_factory) -> None:
    conf = settings_factory(**ASR_ENV)
    for name, mime in [
        ("lesson.mp4", "video/mp4"),
        ("LESSON.MOV", "video/quicktime"),
        ("lesson.m4v", "video/x-m4v"),
        ("lesson.webm", "video/webm"),
        ("lesson.mp4", "application/octet-stream"),
        ("lesson.mp4", "application/mp4"),
        ("lesson.mp4", ""),
    ]:
        suffix = video_service.validate_video(
            conf, name, mime, {"kind": "video", "size": 100, "duration": 60}
        )
        assert suffix in video_service.VIDEO_EXTENSIONS


def test_validate_video_rejects_wrong_format_or_kind(settings_factory) -> None:
    conf = settings_factory(**ASR_ENV)
    with pytest.raises(UnsupportedVideoError) as audio_suffix:
        video_service.validate_video(conf, "lesson.mp3", "audio/mpeg", {"kind": "video"})
    assert audio_suffix.value.code == "unsupported_video_format"
    assert "课堂音频" in audio_suffix.value.message

    with pytest.raises(UnsupportedVideoError):
        video_service.validate_video(conf, "lesson.mp4", "video/mp4", {"kind": "audio"})

    with pytest.raises(UnsupportedVideoError):
        video_service.validate_video(conf, "lesson.mp4", "text/plain", {"kind": "video"})


def test_validate_video_enforces_declared_size_and_duration(settings_factory) -> None:
    conf = settings_factory(
        **ASR_ENV, video_max_file_mb=1, video_max_duration_seconds=60
    )
    with pytest.raises(VideoTooLargeError) as too_large:
        video_service.validate_video(
            conf,
            "lesson.mp4",
            "video/mp4",
            {"kind": "video", "size": 1024 * 1024 + 1, "duration": 10},
        )
    assert too_large.value.code == "video_file_too_large"

    with pytest.raises(VideoTooLongError) as too_long:
        video_service.validate_video(
            conf,
            "lesson.mp4",
            "video/mp4",
            {"kind": "video", "size": 1024, "duration": 61},
        )
    assert too_long.value.code == "video_too_long"

    # 非法字符串按 0 处理，不因畸形 meta 直接 500
    assert (
        video_service.validate_video(
            conf,
            "lesson.mp4",
            "video/mp4",
            {"kind": "video", "size": "not-a-number", "duration": "??"},
        )
        == ".mp4"
    )


def test_video_content_type_falls_back_to_suffix() -> None:
    assert video_service.video_content_type(".mov", "") == "video/quicktime"
    assert video_service.video_content_type(".webm", "video/webm; codecs=vp9") == "video/webm"
    assert video_service.video_content_type(".mp4", "application/octet-stream") == "video/mp4"


# ------------------------------------------------------------------ ffprobe：失败必须显式报错

def test_ffprobe_candidate_maps_windows_ffmpeg_exe(monkeypatch) -> None:
    # 即使测试跑在 Linux，也要按 Windows 路径规则推导同目录 ffprobe.exe
    assert ntpath.normcase(
        video_service._ffprobe_candidate(r"C:\ffmpeg\bin\ffmpeg.exe")
    ) == ntpath.normcase(r"C:\ffmpeg\bin\ffprobe.exe")
    # POSIX 侧用 Path 比较：Windows 上 Path 会返回反斜杠形式
    assert Path(video_service._ffprobe_candidate("/opt/bin/ffmpeg")) == Path(
        "/opt/bin/ffprobe"
    )


def test_abs_ffmpeg_path_finds_sibling_ffprobe(tmp_path: Path) -> None:
    ffmpeg = tmp_path / f"ffmpeg{TOOL_SUFFIX}"
    ffprobe = tmp_path / f"ffprobe{TOOL_SUFFIX}"
    ffmpeg.write_text("#!/bin/sh\n", encoding="utf-8")
    ffprobe.write_text("#!/bin/sh\n", encoding="utf-8")
    if os.name != "nt":
        ffmpeg.chmod(0o755)
        ffprobe.chmod(0o755)

    assert video_service.ffmpeg_available(str(ffmpeg)) is True
    assert video_service.ffprobe_available(str(ffmpeg)) is True
    assert video_service.video_tools_available(str(ffmpeg)) is True


def test_relative_ffmpeg_path_uses_sibling_ffprobe(tmp_path: Path, monkeypatch) -> None:
    tools = tmp_path / "tools"
    tools.mkdir()
    ffmpeg = tools / f"ffmpeg{TOOL_SUFFIX}"
    ffprobe = tools / f"ffprobe{TOOL_SUFFIX}"
    ffmpeg.write_text("#!/bin/sh\n", encoding="utf-8")
    ffprobe.write_text("#!/bin/sh\n", encoding="utf-8")
    if os.name != "nt":
        ffmpeg.chmod(0o755)
        ffprobe.chmod(0o755)
    monkeypatch.chdir(tmp_path)

    relative = f"tools/ffmpeg{TOOL_SUFFIX}"
    assert video_service.ffmpeg_available(relative) is True
    assert Path(video_service._ffprobe_path(relative)) == Path("tools") / f"ffprobe{TOOL_SUFFIX}"


def test_probe_without_ffprobe_fails_closed(monkeypatch) -> None:
    monkeypatch.setattr(video_service, "_ffprobe_path", lambda _path: "")
    with pytest.raises(FFprobeNotAvailableError) as exc:
        video_service.probe_video_duration("/tmp/lesson.mp4")
    assert exc.value.code == "ffprobe_not_available"
    assert "音频上传不受影响" in exc.value.message


def test_probe_start_failure_is_not_zero(monkeypatch) -> None:
    monkeypatch.setattr(video_service, "_ffprobe_path", lambda _path: "/fake/ffprobe")

    def fail(*_args, **_kwargs):
        raise FileNotFoundError("ffprobe missing")

    monkeypatch.setattr(video_service.subprocess, "run", fail)
    with pytest.raises(FFprobeNotAvailableError) as exc:
        video_service.probe_video_duration("/tmp/lesson.mp4")
    assert exc.value.code == "ffprobe_not_available"


def test_probe_timeout_fails_closed(monkeypatch) -> None:
    monkeypatch.setattr(video_service, "_ffprobe_path", lambda _path: "/fake/ffprobe")

    def timeout(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(cmd="ffprobe", timeout=20)

    monkeypatch.setattr(video_service.subprocess, "run", timeout)
    with pytest.raises(VideoProbeError) as exc:
        video_service.probe_video_duration("/tmp/lesson.mp4")
    assert exc.value.code == "video_probe_failed"
    assert "超时" in exc.value.message


def test_probe_oserror_fails_closed(monkeypatch) -> None:
    monkeypatch.setattr(video_service, "_ffprobe_path", lambda _path: "/fake/ffprobe")

    def broken(*_args, **_kwargs):
        raise OSError("permission denied")

    monkeypatch.setattr(video_service.subprocess, "run", broken)
    with pytest.raises(VideoProbeError) as exc:
        video_service.probe_video_duration("/tmp/lesson.mp4")
    assert exc.value.code == "video_probe_failed"
    assert "permission denied" not in exc.value.message


def test_probe_nonzero_does_not_leak_stderr(monkeypatch) -> None:
    monkeypatch.setattr(video_service, "_ffprobe_path", lambda _path: "/fake/ffprobe")
    monkeypatch.setattr(
        video_service.subprocess,
        "run",
        lambda *_a, **_k: subprocess.CompletedProcess(
            args=["ffprobe"],
            returncode=1,
            stdout="",
            stderr="/tmp/apocnote-video/private-test.mp4: Invalid data",
        ),
    )
    with pytest.raises(VideoProbeError) as exc:
        video_service.probe_video_duration("/tmp/lesson.mp4")
    assert exc.value.code == "video_probe_failed"
    assert "/tmp" not in exc.value.message
    assert "Invalid data" not in exc.value.message


@pytest.mark.parametrize("stdout", ["", "NaN", "inf", "-inf", "0", "-1", "not-a-number", "N/A"])
def test_probe_invalid_duration_output_fails_closed(monkeypatch, stdout: str) -> None:
    monkeypatch.setattr(video_service, "_ffprobe_path", lambda _path: "/fake/ffprobe")
    monkeypatch.setattr(
        video_service.subprocess,
        "run",
        lambda *_a, **_k: subprocess.CompletedProcess(
            args=["ffprobe"], returncode=0, stdout=stdout, stderr=""
        ),
    )
    with pytest.raises(VideoProbeError) as exc:
        video_service.probe_video_duration("/tmp/lesson.mp4")
    assert exc.value.code == "video_probe_failed"


def test_probe_accepts_positive_finite_duration(monkeypatch) -> None:
    monkeypatch.setattr(video_service, "_ffprobe_path", lambda _path: "/fake/ffprobe")
    monkeypatch.setattr(
        video_service.subprocess,
        "run",
        lambda *_a, **_k: subprocess.CompletedProcess(
            args=["ffprobe"], returncode=0, stdout="12.5\n", stderr=""
        ),
    )
    assert video_service.probe_video_duration("/tmp/lesson.mp4") == pytest.approx(12.5)


@pytest.mark.skipif(os.name == "nt", reason="Windows 无 POSIX 权限位")
def test_audio_temp_file_and_dir_are_private(temp_root: Path) -> None:
    path = Path(video_service._audio_temp_path("job-perm"))
    assert path.exists(), "mkstemp 文件应保留给 FFmpeg 覆盖，而不是先删除"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    path.unlink()


# ------------------------------------------------------------------ FFmpeg 直接测试


def make_tiny_video(path: Path, *, with_audio: bool) -> None:
    args = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=160x120:d=1",
    ]
    if with_audio:
        args += ["-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-shortest", "-c:a", "aac"]
    else:
        args += ["-an"]
    args += ["-c:v", "mpeg4", str(path)]
    subprocess.run(args, check=True, capture_output=True, text=True)


@requires_ffmpeg
def test_extract_audio_real_ffmpeg_produces_mono_16k_pcm_wav(tmp_path: Path) -> None:
    video = tmp_path / "tiny.mp4"
    output = tmp_path / "tiny.wav"
    make_tiny_video(video, with_audio=True)

    assert video_service.probe_video_duration(str(video)) == pytest.approx(1.0, abs=0.3)
    output.write_bytes(b"")
    asyncio.run(video_service.extract_audio(str(video), str(output)))

    assert output.exists() and output.stat().st_size > 44
    with wave.open(str(output), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getframerate() == 16000
        assert wav.getsampwidth() == 2
        assert wav.getnframes() > 0


@requires_ffmpeg
def test_extract_audio_no_audio_track_fails_loudly(tmp_path: Path) -> None:
    video = tmp_path / "silent.mp4"
    output = tmp_path / "silent.wav"
    make_tiny_video(video, with_audio=False)

    with pytest.raises(VideoExtractError) as exc:
        asyncio.run(video_service.extract_audio(str(video), str(output)))
    assert exc.value.code == "video_extract_failed"
    assert "包含音频轨道" in exc.value.message
    assert not output.exists()


def test_extract_audio_without_ffmpeg_is_unavailable(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(video_service, "_resolve_executable", lambda *_args, **_kwargs: "")
    called = {"spawn": False}

    async def should_not_spawn(*_args, **_kwargs):
        called["spawn"] = True
        raise AssertionError("FFmpeg 缺失时不允许继续执行")

    monkeypatch.setattr(video_service.asyncio, "create_subprocess_exec", should_not_spawn)
    with pytest.raises(FFmpegNotAvailableError) as exc:
        asyncio.run(video_service.extract_audio("/tmp/none.mp4", str(tmp_path / "out.wav")))
    assert exc.value.code == "ffmpeg_not_available"
    assert called["spawn"] is False


def test_extract_audio_timeout_terminates_process(monkeypatch, tmp_path: Path) -> None:
    proc = FakeProcess(hang=True)
    patch_ffmpeg_process(monkeypatch, proc)
    with pytest.raises(VideoExtractError) as exc:
        asyncio.run(
            video_service.extract_audio(
                "/tmp/none.mp4", str(tmp_path / "out.wav"), timeout_seconds=0.01
            )
        )
    assert "超时" in exc.value.message
    assert proc.terminated is True
    assert proc.waited is True


def test_extract_audio_nonzero_does_not_leak_stderr(monkeypatch, tmp_path: Path) -> None:
    proc = FakeProcess(
        returncode=1,
        stderr=b"/tmp/apocnote-video/private-test.mp4: Invalid data found",
    )
    patch_ffmpeg_process(monkeypatch, proc)
    with pytest.raises(VideoExtractError) as exc:
        asyncio.run(video_service.extract_audio("/tmp/none.mp4", str(tmp_path / "out.wav")))
    assert "包含音频轨道" in exc.value.message
    assert "/tmp" not in exc.value.message
    assert "Invalid data" not in exc.value.message


def test_extract_audio_empty_output_is_failure(monkeypatch, tmp_path: Path) -> None:
    proc = FakeProcess(returncode=0)
    patch_ffmpeg_process(monkeypatch, proc)
    with pytest.raises(VideoExtractError) as exc:
        asyncio.run(video_service.extract_audio("/tmp/none.mp4", str(tmp_path / "out.wav")))
    assert "未产出有效音频" in exc.value.message


@pytest.mark.asyncio
async def test_extract_audio_cancellation_stops_process(monkeypatch, tmp_path: Path) -> None:
    proc = FakeProcess(hang=True)
    calls = patch_ffmpeg_process(monkeypatch, proc)
    task = asyncio.create_task(
        video_service.extract_audio(
            "/tmp/none.mp4", str(tmp_path / "out.wav"), timeout_seconds=600
        )
    )
    while not calls:
        await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert proc.terminated is True, "取消时必须终止 FFmpeg 子进程"
    assert proc.waited is True, "清理临时文件前必须等待子进程退出"


# ------------------------------------------------------------------ 路由：成功复用 ASR 链路


def test_video_upload_reuses_oss_asr_and_transcript(
    settings_factory, stub, temp_root, monkeypatch
) -> None:
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(settings_factory, stub, oss, asr)
    monkeypatch.setattr(video_router_module, "ffmpeg_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "ffprobe_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "probe_video_duration", lambda *_a, **_k: 12.5)
    monkeypatch.setattr(video_service, "extract_audio", fake_extract_writes_wav)
    try:
        response = post_video(client)
        assert response.status_code == 202, response.text
        created = response.json()
        assert created["status"] == "uploaded"
        job_id = created["jobId"]

        job = client.get(f"/api/v1/jobs/{job_id}").json()
        assert job["status"] == "generating_note"
        assert job["kind"] == "video_note"
        assert job["originalFilename"] == "课堂录像.mp4"
        assert job["fileType"] == "video/mp4"

        # 只把提取后的 WAV 上传 OSS，原始视频从未进入 OSS
        assert len(oss.uploads) == 1
        key, content_type, data = oss.uploads[0]
        assert key.startswith("apocnote/asr/") and key.endswith(".wav")
        assert content_type == "audio/wav"
        assert data.startswith("RIFF")
        assert oss.deleted == [key]
        assert len(asr.submitted) == 1

        transcript = client.get(f"/api/v1/jobs/{job_id}/transcript").json()
        assert transcript["duration"] == 12.5
        assert transcript["segments"]

        # 临时视频与临时 WAV 都必须清理
        assert leftover_files(temp_root, job_id) == []
        assert not list((temp_root / "apocnote-video").glob(f"{job_id}-*"))
    finally:
        client.__exit__(None, None, None)


def test_video_upload_missing_ffmpeg_returns_503_but_audio_still_works(
    settings_factory, stub, monkeypatch
) -> None:
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(settings_factory, stub, oss, asr)
    monkeypatch.setattr(video_router_module, "ffmpeg_available", lambda *_a, **_k: False)
    try:
        response = post_video(client)
        assert response.status_code == 503
        error = response.json()["error"]
        assert error["code"] == "ffmpeg_not_available"
        assert "音频上传不受影响" in error["message"]
        assert not oss.uploads and not asr.submitted

        # 音频入口不受 FFmpeg 缺失影响
        audio = client.post(
            "/api/v1/asr",
            files={"file": ("课堂.mp3", b"ID3-fake", "audio/mpeg")},
            data={"meta": json.dumps({"kind": "audio", "size": 8, "duration": 1})},
        )
        assert audio.status_code == 202, audio.text
    finally:
        client.__exit__(None, None, None)


def test_video_upload_missing_ffprobe_returns_503_and_audio_still_works(
    settings_factory, stub, temp_root, monkeypatch
) -> None:
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(settings_factory, stub, oss, asr)
    monkeypatch.setattr(video_router_module, "ffmpeg_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "ffprobe_available", lambda *_a, **_k: False)
    try:
        response = post_video(client)
        assert response.status_code == 503
        error = response.json()["error"]
        assert error["code"] == "ffprobe_not_available"
        assert "音频上传不受影响" in error["message"]
        assert not oss.uploads and not asr.submitted
        assert not list((temp_root / "apocnote-video").glob("job-*"))

        audio = client.post(
            "/api/v1/asr",
            files={"file": ("课堂.mp3", b"ID3-fake", "audio/mpeg")},
            data={"meta": json.dumps({"kind": "audio", "size": 8, "duration": 1})},
        )
        assert audio.status_code == 202, audio.text
    finally:
        client.__exit__(None, None, None)


def test_video_probe_failure_returns_422_cleans_temp_and_creates_no_job(
    settings_factory, stub, temp_root, monkeypatch
) -> None:
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(settings_factory, stub, oss, asr)
    monkeypatch.setattr(video_router_module, "ffmpeg_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "ffprobe_available", lambda *_a, **_k: True)

    def broken_probe(*_a, **_k):
        raise VideoProbeError("无法读取视频时长。请确认文件完整。")

    monkeypatch.setattr(video_router_module, "probe_video_duration", broken_probe)
    try:
        response = post_video(client)
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "video_probe_failed"
        assert "/tmp" not in error["message"]
        assert not oss.uploads and not asr.submitted
        # 探测失败时临时视频也必须清理，且不能创建 ASR 任务
        assert not list((temp_root / "apocnote-video").glob("job-*"))
    finally:
        client.__exit__(None, None, None)


def test_video_probe_ffprobe_disappears_returns_503_and_cleans_temp(
    settings_factory, stub, temp_root, monkeypatch
) -> None:
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(settings_factory, stub, oss, asr)
    monkeypatch.setattr(video_router_module, "ffmpeg_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "ffprobe_available", lambda *_a, **_k: True)

    def race(*_a, **_k):
        raise FFprobeNotAvailableError("服务器未安装 ffprobe，无法核实视频时长。")

    monkeypatch.setattr(video_router_module, "probe_video_duration", race)
    try:
        response = post_video(client)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "ffprobe_not_available"
        assert not oss.uploads and not asr.submitted
        assert not list((temp_root / "apocnote-video").glob("job-*"))
    finally:
        client.__exit__(None, None, None)


def test_video_upload_rejects_bad_format_size_and_duration(
    settings_factory, stub, temp_root, monkeypatch
) -> None:
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(
        settings_factory,
        stub,
        oss,
        asr,
        video_max_file_mb=1,
        video_max_duration_seconds=60,
    )
    monkeypatch.setattr(video_router_module, "ffmpeg_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "ffprobe_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "probe_video_duration", lambda *_a, **_k: 12.5)
    try:
        wrong_ext = post_video(client, name="课堂.mp3", content=b"ID3", mime="audio/mpeg")
        assert wrong_ext.status_code == 415
        assert wrong_ext.json()["error"]["code"] == "unsupported_video_format"

        wrong_mime = post_video(client, name="课堂.mp4", mime="text/plain")
        assert wrong_mime.status_code == 415

        declared_big = post_video(
            client,
            meta={"name": "课堂.mp4", "size": 1024 * 1024 + 1, "type": "video/mp4", "kind": "video", "duration": 10},
        )
        assert declared_big.status_code == 413
        assert declared_big.json()["error"]["code"] == "video_file_too_large"

        declared_long = post_video(
            client,
            meta={"name": "课堂.mp4", "size": 10, "type": "video/mp4", "kind": "video", "duration": 61},
        )
        assert declared_long.status_code == 422
        assert declared_long.json()["error"]["code"] == "video_too_long"

        actual_big = post_video(client, content=b"x" * (1024 * 1024 + 1))
        assert actual_big.status_code == 413
        assert actual_big.json()["error"]["code"] == "video_file_too_large"

        empty = post_video(client, content=b"")
        assert empty.status_code == 422
        assert empty.json()["error"]["code"] == "empty_video_file"

        assert not oss.uploads and not asr.submitted
        assert not list((temp_root / "apocnote-video").glob("job-*"))
    finally:
        client.__exit__(None, None, None)


def test_video_actual_duration_probe_rejects_long_video(
    settings_factory, stub, temp_root, monkeypatch
) -> None:
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(
        settings_factory, stub, oss, asr, video_max_duration_seconds=60
    )
    monkeypatch.setattr(video_router_module, "ffmpeg_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "ffprobe_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "probe_video_duration", lambda *_a, **_k: 61.0)
    try:
        response = post_video(client)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "video_too_long"
        assert not oss.uploads and not asr.submitted
        # 已落盘的临时视频也要删除
        assert not list((temp_root / "apocnote-video").glob("job-*"))
    finally:
        client.__exit__(None, None, None)


def test_video_upload_requires_oss_and_paraformer(settings_factory, stub, monkeypatch) -> None:
    monkeypatch.setattr(video_router_module, "ffmpeg_available", lambda *_a, **_k: True)
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(
        settings_factory,
        stub,
        oss,
        asr,
        oss_access_key_id="",
        oss_access_key_secret="",
        oss_endpoint="",
        oss_bucket="",
    )
    try:
        response = post_video(client)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "oss_not_configured"
    finally:
        client.__exit__(None, None, None)

    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(
        settings_factory, stub, oss, asr, bailian_api_key="", bailian_workspace_id=""
    )
    try:
        response = post_video(client)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "paraformer_not_configured"
        assert not oss.uploads and not asr.submitted
    finally:
        client.__exit__(None, None, None)


def test_video_extract_failure_marks_job_failed_and_cleans_files(
    settings_factory, stub, temp_root, monkeypatch
) -> None:
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(settings_factory, stub, oss, asr)
    monkeypatch.setattr(video_router_module, "ffmpeg_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "ffprobe_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "probe_video_duration", lambda *_a, **_k: 12.5)

    async def no_audio(_video_path: str, _output_path: str, **_: Any) -> None:
        raise VideoExtractError(
            "无法从视频中提取音轨。请确认视频包含音频轨道，且格式为 MP4 / MOV / M4V / WEBM。"
        )

    monkeypatch.setattr(video_service, "extract_audio", no_audio)
    try:
        response = post_video(client)
        assert response.status_code == 202, response.text
        job_id = response.json()["jobId"]

        job = client.get(f"/api/v1/jobs/{job_id}").json()
        assert job["status"] == "failed"
        assert job["errorCode"] == "video_extract_failed"
        assert "包含音频轨道" in job["errorMessage"]
        assert not oss.uploads and not asr.submitted
        assert leftover_files(temp_root, job_id) == []
    finally:
        client.__exit__(None, None, None)


def test_video_extract_timeout_marks_job_failed_and_cleans_files(
    settings_factory, stub, temp_root, monkeypatch
) -> None:
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(settings_factory, stub, oss, asr)
    monkeypatch.setattr(video_router_module, "ffmpeg_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "ffprobe_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "probe_video_duration", lambda *_a, **_k: 12.5)

    async def timeout(_video_path: str, _output_path: str, **_: Any) -> None:
        raise VideoExtractError("视频音轨提取超时（600 秒），请缩短视频或先导出音频。")

    monkeypatch.setattr(video_service, "extract_audio", timeout)
    try:
        response = post_video(client)
        assert response.status_code == 202, response.text
        job_id = response.json()["jobId"]
        job = client.get(f"/api/v1/jobs/{job_id}").json()
        assert job["status"] == "failed"
        assert job["errorCode"] == "video_extract_failed"
        assert "超时" in job["errorMessage"]
        assert leftover_files(temp_root, job_id) == []
    finally:
        client.__exit__(None, None, None)


def test_video_unexpected_error_does_not_leak_temp_path(
    settings_factory, stub, temp_root, monkeypatch
) -> None:
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(settings_factory, stub, oss, asr)
    monkeypatch.setattr(video_router_module, "ffmpeg_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "ffprobe_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "probe_video_duration", lambda *_a, **_k: 12.5)

    async def leaky(_video_path: str, _output_path: str, **_: Any) -> None:
        raise OSError(
            "cannot open /tmp/apocnote-video/private-test.mp4; "
            r"command=ffmpeg -i C:\Users\teacher\private-test.mp4"
        )

    monkeypatch.setattr(video_service, "extract_audio", leaky)
    try:
        response = post_video(client)
        assert response.status_code == 202, response.text
        job_id = response.json()["jobId"]

        raw = client.get(f"/api/v1/jobs/{job_id}").text
        job = json.loads(raw)
        assert job["status"] == "failed"
        assert job["errorCode"] == "video_extract_failed"
        assert "视频处理失败" in job["errorMessage"]
        for secret in (
            "/tmp/apocnote-video/private-test.mp4",
            "C:\\Users\\teacher",
            "cannot open",
            "ffmpeg -i",
            "OSError",
        ):
            assert secret not in raw
        assert leftover_files(temp_root, job_id) == []
    finally:
        client.__exit__(None, None, None)


def test_run_video_job_cancelled_marks_failed_and_cleans_files(
    settings_factory, stub, temp_root, monkeypatch
) -> None:
    oss, asr = FakeOss(), FakeAsr()
    conf = settings_factory(**ASR_ENV)
    db = Database(conf.database_url)
    db.create_all()
    video_file = Path(video_service.video_temp_dir()) / "job-video-cancel.mp4"
    video_file.write_bytes(VIDEO_BYTES)
    with db.session_factory() as session:
        job_repository.create_job(
            session, "job-video-cancel", kind="video_note", original_filename="课堂.mp4"
        )

    async def cancelled(_video_path: str, _output_path: str, **_: Any) -> None:
        raise asyncio.CancelledError

    monkeypatch.setattr(video_service, "extract_audio", cancelled)

    async def run() -> None:
        with pytest.raises(asyncio.CancelledError):
            await video_service.run_video_job(
                job_id="job-video-cancel",
                video_path=str(video_file),
                db=db,
                oss=oss,
                asr=asr,
                timeout_seconds=1,
                poll_interval_seconds=2,
                signed_url_ttl_seconds=900,
            )

    asyncio.run(run())
    with db.session_factory() as session:
        record = job_repository.get_job(session, "job-video-cancel")
        assert record is not None
        assert record.status == job_repository.STATUS_FAILED
        assert record.error_code == "job_cancelled"
        assert "取消" in (record.error_message or "")
    assert not video_file.exists()
    assert leftover_files(temp_root, "job-video-cancel") == []
    assert not oss.uploads and not asr.submitted


def test_restart_marks_extracting_audio_job_failed(settings_factory, stub) -> None:
    oss, asr = FakeOss(), FakeAsr()
    conf = settings_factory(**ASR_ENV)
    first = TestClient(create_app(conf, transport=stub.transport, oss_service=oss, asr_service=asr))
    first.__enter__()
    with first.app.state.db.session_factory() as session:
        job_repository.create_job(
            session, "job_video_inflight", kind="video_note", original_filename="课堂.mp4"
        )
        job_repository.update_job(
            session,
            "job_video_inflight",
            status=job_repository.STATUS_EXTRACTING_AUDIO,
        )
    first.__exit__(None, None, None)

    second = TestClient(create_app(conf, transport=stub.transport, oss_service=oss, asr_service=asr))
    second.__enter__()
    try:
        job = second.get("/api/v1/jobs/job_video_inflight").json()
        assert job["status"] == "failed"
        assert job["errorCode"] == "server_restarted"
        assert "重新上传音频 / 视频" in job["errorMessage"]
    finally:
        second.__exit__(None, None, None)


# ------------------------------------------------------------------ 取消 / 竞态（Windows 回归）


def test_cancel_during_probe_cleans_temp_without_job_and_keeps_cancelled_error(
    settings_factory, temp_root: Path, monkeypatch
) -> None:
    """P1：探测期间取消——ffprobe 可能仍持有临时视频，Windows 上不能立刻 unlink。"""
    oss, asr = FakeOss(), FakeAsr()
    request, db, _ = make_direct_video_request(settings_factory, oss, asr)
    monkeypatch.setattr(video_router_module, "ffmpeg_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "ffprobe_available", lambda *_a, **_k: True)

    started = threading.Event()
    release = threading.Event()

    def slow_probe(path: str, *_args: Any, **_kwargs: Any) -> float:
        # 持有临时视频句柄：Windows 上此刻 unlink 会 WinError 32。
        with open(path, "rb"):
            started.set()
            release.wait(10)
        return 12.5

    monkeypatch.setattr(video_router_module, "probe_video_duration", slow_probe)
    background = BackgroundTasks()

    async def scenario() -> None:
        task = asyncio.create_task(
            video_router_module.submit_video(
                request, background, video_upload_file(), video_meta(), "zh-CN:高等数学"
            )
        )
        await wait_until_event(started)
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task.cancelled() is True, "原始 CancelledError 不能被 PermissionError 替换"

    asyncio.run(scenario())

    assert all_jobs(db) == [], "探测期间取消不得创建 job"
    assert not oss.uploads and not asr.submitted
    assert leftover_video_files(temp_root) == [], "临时视频必须删除"
    assert background.tasks == [], "取消后不得调度后台任务"


def test_cancel_with_probe_outliving_grace_never_unlinks_held_file(
    settings_factory, temp_root: Path, monkeypatch
) -> None:
    """P1：探测线程超过宽限期仍未结束时，先不删文件，结束后兜底清理。"""
    oss, asr = FakeOss(), FakeAsr()
    request, db, _ = make_direct_video_request(settings_factory, oss, asr)
    monkeypatch.setattr(video_router_module, "ffmpeg_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "ffprobe_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "_PROBE_SETTLE_GRACE_SECONDS", 0.05)

    started = threading.Event()
    release = threading.Event()

    def slow_probe(path: str, *_args: Any, **_kwargs: Any) -> float:
        with open(path, "rb"):
            started.set()
            release.wait(10)
        return 12.5

    monkeypatch.setattr(video_router_module, "probe_video_duration", slow_probe)
    background = BackgroundTasks()

    async def scenario() -> None:
        task = asyncio.create_task(
            video_router_module.submit_video(
                request, background, video_upload_file(), video_meta(), "zh-CN:高等数学"
            )
        )
        await wait_until_event(started)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert leftover_video_files(temp_root), "探测线程仍持有文件时不允许删除临时视频"
        release.set()
        for _ in range(200):
            if not leftover_video_files(temp_root):
                break
            await asyncio.sleep(0.02)

    asyncio.run(scenario())

    assert all_jobs(db) == []
    assert leftover_video_files(temp_root) == [], "探测线程结束后必须兜底删除临时视频"
    assert not oss.uploads and not asr.submitted
    assert background.tasks == []


def test_cancel_while_creating_job_marks_it_failed_and_cleans_temp(
    settings_factory, temp_root: Path, monkeypatch
) -> None:
    """P2：建 job 与后台调度的取消竞态——绝不留下 uploaded 且没有 worker 的孤儿任务。"""
    oss, asr = FakeOss(), FakeAsr()
    request, db, _ = make_direct_video_request(settings_factory, oss, asr)
    monkeypatch.setattr(video_router_module, "ffmpeg_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "ffprobe_available", lambda *_a, **_k: True)
    monkeypatch.setattr(video_router_module, "probe_video_duration", lambda *_a, **_k: 12.5)

    real_create = job_repository.create_job
    started = threading.Event()
    release = threading.Event()

    def slow_create(*args: Any, **kwargs: Any):
        started.set()
        release.wait(10)
        return real_create(*args, **kwargs)

    monkeypatch.setattr(job_repository, "create_job", slow_create)
    background = BackgroundTasks()

    async def scenario() -> None:
        task = asyncio.create_task(
            video_router_module.submit_video(
                request, background, video_upload_file(), video_meta(), "zh-CN:高等数学"
            )
        )
        await wait_until_event(started)
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task.cancelled() is True

    asyncio.run(scenario())

    jobs = all_jobs(db)
    assert len(jobs) == 1, "线程已提交的 job 不能凭空消失"
    assert jobs[0].status == job_repository.STATUS_FAILED, "不能留下 uploaded 孤儿任务"
    assert jobs[0].error_code == "job_cancelled"
    assert jobs[0].status not in job_repository.IN_FLIGHT_STATUSES
    assert leftover_files(temp_root, jobs[0].job_id) == []
    assert leftover_video_files(temp_root) == []
    assert not oss.uploads and not asr.submitted
    assert background.tasks == []


# ------------------------------------------------------------------ 错误码 / 信号量 / 可执行文件 / 启动清理


def test_downstream_failure_after_extract_uses_pipeline_error_code(
    settings_factory, temp_root: Path, monkeypatch
) -> None:
    """P3：音轨提取成功后，下游非 APIError 异常不能记成 video_extract_failed。"""
    oss, asr = FakeOss(), FakeAsr()
    conf = settings_factory(**ASR_ENV)
    db = Database(conf.database_url)
    db.create_all()
    video_file = Path(video_service.video_temp_dir()) / "job-video-downstream.mp4"
    video_file.write_bytes(VIDEO_BYTES)
    with db.session_factory() as session:
        job_repository.create_job(
            session, "job-video-downstream", kind="video_note", original_filename="课堂.mp4"
        )

    async def fake_extract(_video_path: str, output_path: str, **_: Any) -> None:
        Path(output_path).write_bytes(b"RIFF\x00\x00\x00\x00WAVE")

    async def broken_pipeline(**_kwargs: Any) -> None:
        raise RuntimeError("下游崩溃 /tmp/apocnote-video/job-x.wav")

    monkeypatch.setattr(video_service, "extract_audio", fake_extract)
    monkeypatch.setattr(video_service, "run_asr_job", broken_pipeline)

    asyncio.run(
        video_service.run_video_job(
            job_id="job-video-downstream",
            video_path=str(video_file),
            db=db,
            oss=oss,
            asr=asr,
            timeout_seconds=1,
            poll_interval_seconds=1,
            signed_url_ttl_seconds=900,
        )
    )

    with db.session_factory() as session:
        record = job_repository.get_job(session, "job-video-downstream")
        assert record is not None
        assert record.status == job_repository.STATUS_FAILED
        assert record.error_code == "video_pipeline_failed"
        assert record.error_code != "video_extract_failed"
        assert "转写" in (record.error_message or "")
        assert "job-x.wav" not in (record.error_message or "")
        assert "/tmp" not in (record.error_message or "")
    assert not video_file.exists()
    assert not oss.uploads and not asr.submitted


def test_extract_stage_unexpected_error_keeps_video_extract_failed_code(
    settings_factory, temp_root: Path, monkeypatch
) -> None:
    """P3 对照：提取阶段的意外异常仍然归为 video_extract_failed，且信息脱敏。"""
    oss, asr = FakeOss(), FakeAsr()
    conf = settings_factory(**ASR_ENV)
    db = Database(conf.database_url)
    db.create_all()
    video_file = Path(video_service.video_temp_dir()) / "job-video-extract-crash.mp4"
    video_file.write_bytes(VIDEO_BYTES)
    with db.session_factory() as session:
        job_repository.create_job(
            session, "job-video-extract-crash", kind="video_note", original_filename="课堂.mp4"
        )

    async def broken_extract(_video_path: str, _output_path: str, **_: Any) -> None:
        raise OSError("cannot open /tmp/apocnote-video/private-test.mp4")

    monkeypatch.setattr(video_service, "extract_audio", broken_extract)

    asyncio.run(
        video_service.run_video_job(
            job_id="job-video-extract-crash",
            video_path=str(video_file),
            db=db,
            oss=oss,
            asr=asr,
            timeout_seconds=1,
            poll_interval_seconds=1,
            signed_url_ttl_seconds=900,
        )
    )

    with db.session_factory() as session:
        record = job_repository.get_job(session, "job-video-extract-crash")
        assert record is not None
        assert record.error_code == "video_extract_failed"
        assert "视频处理失败" in (record.error_message or "")
        assert "private-test" not in (record.error_message or "")
        assert "/tmp" not in (record.error_message or "")
    assert not video_file.exists()
    assert not oss.uploads and not asr.submitted


def test_extract_semaphore_reusable_across_event_loops() -> None:
    """P4：模块级 Semaphore 不能绑定到第一个事件循环。"""

    async def contend() -> int:
        state = {"active": 0, "peak": 0}

        async def worker() -> None:
            async with video_service._EXTRACT_SEMAPHORE:
                state["active"] += 1
                state["peak"] = max(state["peak"], state["active"])
                await asyncio.sleep(0.01)
                state["active"] -= 1

        await asyncio.gather(*(worker() for _ in range(3)))
        return state["peak"]

    assert asyncio.run(contend()) == 1, "同一事件循环内必须串行"
    assert asyncio.run(contend()) == 1, "第二个事件循环复用同一信号量不得抛 RuntimeError"


def test_windows_only_accepts_exe_as_ffmpeg(monkeypatch, tmp_path: Path) -> None:
    """P5：Windows 上 .bat / .cmd / 普通文件都不是可用的 FFmpeg。"""
    monkeypatch.setattr(video_service, "_windows_rules", lambda: True)
    exe = tmp_path / "ffmpeg.exe"
    exe.write_bytes(b"MZ fake exe")
    assert video_service._is_executable(str(exe)) is True
    assert video_service.ffmpeg_available(str(exe)) is True

    # 每个被拒绝的文件单独一个目录，避免「省略扩展名 → 补 .exe」命中 exe
    for name in ("ffmpeg.bat", "ffmpeg.cmd", "ffmpeg"):
        isolated = tmp_path / name.replace(".", "_")
        isolated.mkdir()
        rejected = isolated / name
        if name == "ffmpeg":
            rejected.write_text("not a program", encoding="utf-8")
        else:
            rejected.write_text("@echo off\r\n", encoding="utf-8")
        assert video_service._is_executable(str(rejected)) is False
        assert video_service.ffmpeg_available(str(rejected)) is False


def test_windows_ffprobe_must_be_exe(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(video_service, "_windows_rules", lambda: True)
    ffmpeg = tmp_path / "ffmpeg.exe"
    ffmpeg.write_bytes(b"MZ")
    (tmp_path / "ffprobe.bat").write_text("@echo off\r\n", encoding="utf-8")
    assert video_service.ffprobe_available(str(ffmpeg)) is False
    assert video_service.video_tools_available(str(ffmpeg)) is False

    (tmp_path / "ffprobe.exe").write_bytes(b"MZ")
    assert video_service.ffprobe_available(str(ffmpeg)) is True
    assert video_service.video_tools_available(str(ffmpeg)) is True


def test_windows_path_lookup_rejects_cmd_and_bat(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(video_service, "_windows_rules", lambda: True)
    bat = tmp_path / "ffmpeg.bat"
    bat.write_text("@echo off\r\n", encoding="utf-8")
    monkeypatch.setattr(video_service.shutil, "which", lambda _name: str(bat))
    assert video_service._resolve_executable("ffmpeg") == ""

    exe = tmp_path / "ffmpeg.exe"
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(video_service.shutil, "which", lambda _name: str(exe))
    assert video_service._resolve_executable("ffmpeg") == str(exe)


def test_cleanup_stale_temp_files_removes_only_old_files(temp_root: Path) -> None:
    """P6：启动清理只删超过 24 小时的旧文件。"""
    directory = video_service.video_temp_dir()
    old_video = directory / "job-crashed-1.mp4"
    old_audio = directory / "job-crashed-1.wav"
    fresh = directory / "job-active-2.mp4"
    for path in (old_video, old_audio, fresh):
        path.write_bytes(b"x")
    stale = time.time() - 48 * 3600
    os.utime(old_video, (stale, stale))
    os.utime(old_audio, (stale, stale))

    removed = video_service.cleanup_stale_temp_files()

    assert removed == 2
    assert not old_video.exists() and not old_audio.exists()
    assert fresh.exists(), "当前会话的新文件不能被删"


def test_startup_cleans_stale_temp_files(settings_factory, stub, temp_root: Path) -> None:
    directory = video_service.video_temp_dir()
    stale = directory / "job-killed-process.mp4"
    stale.write_bytes(b"x")
    ts = time.time() - 25 * 3600
    os.utime(stale, (ts, ts))

    oss, asr = FakeOss(), FakeAsr()
    conf = settings_factory(**ASR_ENV)
    client = TestClient(
        create_app(conf, transport=stub.transport, oss_service=oss, asr_service=asr)
    )
    client.__enter__()
    try:
        assert not stale.exists(), "启动时必须清掉崩溃遗留的临时视频"
    finally:
        client.__exit__(None, None, None)

