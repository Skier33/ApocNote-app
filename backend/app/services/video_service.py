"""视频音轨提取：MP4 / MOV 等 → 单声道 16 kHz PCM WAV → 复用现有 ASR 链路。

边界（与 Final 阶段方案一致）：
- 只提取音轨，不做画面理解、OCR 或视频网站解析；
- FFmpeg / ffprobe 是系统依赖，任一缺失时视频接口明确返回 503，不影响音频上传；
- 服务端必须先用 ffprobe 取得有效时长，探测失败绝不放行；
- 临时视频与临时音频在成功 / 失败 / 超时 / 取消后都清理；
- 不把本地路径、FFmpeg / ffprobe 原始 stderr、密钥或签名 URL 返回给前端。
"""

from __future__ import annotations

import asyncio
import logging
import math
import ntpath
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from ..config import Settings
from ..database import Database
from . import job_repository
from .asr_pipeline import run_asr_job
from .asr_service import AsrClient
from .errors import (
    APIError,
    FFmpegNotAvailableError,
    FFprobeNotAvailableError,
    UnsupportedVideoError,
    VideoExtractError,
    VideoProbeError,
    VideoTooLargeError,
    VideoTooLongError,
)
from .oss_service import OssClient

logger = logging.getLogger("apocnote.video")

VIDEO_EXTENSIONS = (".mp4", ".mov", ".m4v", ".webm")
VIDEO_MIME_BY_EXT = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".m4v": "video/x-m4v",
    ".webm": "video/webm",
}
_ALLOWED_APPLICATION_MIME = {"application/octet-stream", "application/mp4"}

# ffprobe 只读元数据，正常在 1 秒内返回；给 20 秒足够覆盖大文件 / 慢磁盘。
_FFPROBE_TIMEOUT_SECONDS = 20.0
# 取消 / 超时后先 terminate，仍不退出的进程最多再等 5 秒，然后 kill。
_PROCESS_STOP_TIMEOUT_SECONDS = 5.0
_WINDOWS_ABS_RE = re.compile(r"^[A-Za-z]:[\\/]")

# 删除临时文件时的有限重试：Windows 上 ffprobe / FFmpeg 退出后句柄可能
# 短暂仍被占用（WinError 32 / PermissionError）。
_UNLINK_ATTEMPTS = 5
_UNLINK_RETRY_DELAY_SECONDS = 0.1

# 进程崩溃 / 被强杀时留下的临时文件在启动时清理；只删超过该年龄的文件。
STALE_TEMP_MAX_AGE_SECONDS = 24 * 60 * 60


class _LoopSemaphore:
    """按事件循环懒创建的信号量（替代模块级 asyncio.Semaphore）。

    Python 3.13 的 asyncio.Semaphore 在首次等待时绑定当前事件循环；
    模块级单例被第二个事件循环（测试 / 嵌入式调用）复用时抛
    "bound to a different event loop"。这里每个 loop 各持有一把锁，
    语义仍然是「同一进程内串行提取」。
    """

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._locks: dict[asyncio.AbstractEventLoop, asyncio.Semaphore] = {}

    def _lock(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        for closed in [known for known in self._locks if known.is_closed()]:
            del self._locks[closed]
        lock = self._locks.get(loop)
        if lock is None:
            lock = asyncio.Semaphore(self._limit)
            self._locks[loop] = lock
        return lock

    async def __aenter__(self) -> None:
        await self._lock().acquire()

    async def __aexit__(self, *_exc_info: Any) -> None:
        self._lock().release()


# 同一进程内串行做 FFmpeg 提取，避免多个大视频同时抢占 CPU / 磁盘。
_EXTRACT_SEMAPHORE = _LoopSemaphore(1)


def _windows_rules() -> bool:
    """是否按 Windows 规则判定可执行文件；单测里可以伪装成 Windows。"""
    return os.name == "nt"


def _is_windows_style(path: str) -> bool:
    """在 Linux 上也能识别 ``C:\\...`` 形式，便于单测 Windows 路径规则。"""
    return bool(_WINDOWS_ABS_RE.match(path)) or "\\" in path


def _is_path_like(command: str) -> bool:
    return bool(_WINDOWS_ABS_RE.match(command)) or os.path.isabs(command) or "/" in command or "\\" in command


def _is_executable(path: str) -> bool:
    if not path:
        return False
    try:
        candidate = Path(path)
        if not candidate.is_file():
            return False
        if _windows_rules():
            # Windows 没有 POSIX 可执行位；FFmpeg / ffprobe 只接受 .exe，
            # 避免 FFMPEG_PATH 指向 .bat / .cmd / 普通文本文件时预检通过、执行才失败。
            return candidate.suffix.lower() == ".exe"
        return os.access(candidate, os.X_OK)
    except OSError:
        return False


def _resolve_executable(command: str) -> str:
    """解析 FFmpeg 路径。

    规则（与 README 保持一致）：
    - 纯命令名（如 ``ffmpeg``）从 PATH 查找；
    - 绝对路径 / 含目录分隔符的路径按文件系统路径处理，相对路径相对于工作目录；
    - 只有真实存在且可执行的文件才返回，否则返回空串；
    - Windows 上只接受 .exe（PATH 命中的 .cmd / .bat 也会被拒绝）。
    """
    text = (command or "").strip() or "ffmpeg"
    expanded = os.path.expanduser(text)
    if not _is_path_like(text):
        found = shutil.which(text) or ""
        return found if _is_executable(found) else ""

    candidate = Path(expanded)
    if _is_executable(str(candidate)):
        return str(candidate)
    # Windows 下 FFMPEG_PATH 可能省略 .exe，只补齐 .exe（.cmd / .bat 不是 FFmpeg）。
    if _windows_rules() and candidate.suffix == "":
        alternative = candidate.with_suffix(".exe")
        if _is_executable(str(alternative)):
            return str(alternative)
    return ""


def ffmpeg_available(ffmpeg_path: str = "ffmpeg") -> bool:
    return bool(_resolve_executable(ffmpeg_path))


def _ffprobe_candidate(ffmpeg_path: str) -> str:
    """由 FFmpeg 路径推导同目录 ffprobe 路径（不检查文件是否存在）。

    - ``/usr/bin/ffmpeg`` → ``/usr/bin/ffprobe``；
    - ``C:\\ffmpeg\\bin\\ffmpeg.exe`` → ``C:\\ffmpeg\\bin\\ffprobe.exe``；
    - 纯命令名 ``ffmpeg`` → 交给 PATH 查找 ``ffprobe``。
    """
    text = (ffmpeg_path or "").strip() or "ffmpeg"
    if _is_windows_style(text):
        directory = ntpath.dirname(text)
        stem, ext = ntpath.splitext(ntpath.basename(text))
        name = "ffprobe" + (ext if stem.lower() == "ffmpeg" else (".exe" if _windows_rules() else ext))
        return ntpath.join(directory, name)

    if _is_path_like(text):
        return str(Path(os.path.expanduser(text)).with_name("ffprobe"))
    return shutil.which("ffprobe") or ""


def _ffprobe_candidates(ffmpeg_path: str) -> list[str]:
    primary = _ffprobe_candidate(ffmpeg_path)
    candidates = [primary] if primary else []
    # Windows 下省略扩展名时，ffprobe 实际通常是 ffprobe.exe。
    if _windows_rules() and primary and not ntpath.splitext(primary)[1]:
        candidates.append(primary + ".exe")
    return candidates


def _ffprobe_path(ffmpeg_path: str) -> str:
    for candidate in _ffprobe_candidates(ffmpeg_path):
        if _is_executable(candidate):
            return candidate
    return ""


def ffprobe_available(ffmpeg_path: str = "ffmpeg") -> bool:
    return bool(_ffprobe_path(ffmpeg_path))


def video_tools_available(ffmpeg_path: str = "ffmpeg") -> bool:
    """视频入口要求 FFmpeg 与 ffprobe 同时可用；音频入口不调用本函数。"""
    return ffmpeg_available(ffmpeg_path) and ffprobe_available(ffmpeg_path)


def probe_video_duration(video_path: str, ffmpeg_path: str = "ffmpeg") -> float:
    """用 ffprobe 读取视频总时长。

    只有取得有限且大于 0 的秒数才返回；缺失 / 启动失败 / 超时 / 非零退出 /
    空输出 / NaN / Infinity / 非数字全部抛错，绝不以 0 秒放行。
    """
    ffprobe = _ffprobe_path(ffmpeg_path)
    if not ffprobe:
        raise FFprobeNotAvailableError(
            "服务器未安装 ffprobe，无法核实视频时长，视频入口不可用。"
            "请安装与 FFmpeg 配套的 ffprobe；音频上传不受影响。"
        )
    try:
        result = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                video_path,
            ],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=_FFPROBE_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise VideoProbeError(
            "读取视频时长超时，无法确认文件是否超过限制。请更换视频或先导出音频。"
        ) from exc
    except FileNotFoundError as exc:
        raise FFprobeNotAvailableError(
            "服务器未安装 ffprobe，无法核实视频时长，视频入口不可用。"
        ) from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise VideoProbeError(
            "无法启动 ffprobe 读取视频时长，请稍后重试或先导出音频。"
        ) from exc

    if result.returncode != 0:
        logger.warning(
            "ffprobe 读取时长失败 code=%s stderr=%s",
            result.returncode,
            (result.stderr or "")[-500:],
        )
        raise VideoProbeError(
            "无法读取视频时长。请确认文件是完整可播放的 MP4 / MOV / M4V / WEBM 视频。"
        )

    output = (result.stdout or "").strip()
    if not output:
        raise VideoProbeError(
            "ffprobe 未返回视频时长。请确认文件是完整可播放的 MP4 / MOV / M4V / WEBM 视频。"
        )
    for line in reversed(output.splitlines()):
        try:
            value = float(line.strip())
        except ValueError:
            continue
        if math.isfinite(value) and value > 0:
            return value
    raise VideoProbeError(
        "ffprobe 返回的视频时长无效（必须为大于 0 的有限秒数）。请更换视频后重试。"
    )


def validate_video(
    settings: Settings,
    filename: str,
    content_type: str,
    meta: dict[str, Any],
) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in VIDEO_EXTENSIONS:
        raise UnsupportedVideoError(
            f"视频只支持 {', '.join(VIDEO_EXTENSIONS)} 格式，收到 {suffix or '未知格式'}。"
            "音频请走课堂音频入口。"
        )
    if meta.get("kind") == "audio":
        raise UnsupportedVideoError("视频入口不接受音频文件，请切换到课堂音频。")

    mime = content_type.split(";", 1)[0].strip().lower()
    if mime and not mime.startswith("video/") and mime not in _ALLOWED_APPLICATION_MIME:
        raise UnsupportedVideoError(
            f"文件类型 {mime} 不是受支持的视频类型（扩展名 {suffix}）。"
        )

    max_bytes = settings.video_max_file_bytes
    try:
        declared = int(meta.get("size") or 0)
    except (TypeError, ValueError):
        declared = 0
    if declared > max_bytes:
        raise VideoTooLargeError(
            f"视频超过 {settings.video_max_file_mb}MB 上限（声明大小 {declared} 字节）。"
        )

    try:
        duration = float(meta.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0
    if duration > settings.video_max_duration_seconds:
        raise VideoTooLongError(
            f"视频时长超过 {settings.video_max_duration_seconds // 3600} 小时上限；"
            "请截取需要处理的片段，或先导出音频。"
        )
    return suffix


def video_content_type(suffix: str, raw: str = "") -> str:
    mime = raw.split(";", 1)[0].strip().lower()
    if mime.startswith("video/"):
        return mime
    return VIDEO_MIME_BY_EXT.get(suffix, "video/mp4")


def video_temp_dir() -> Path:
    """视频 / 音频临时目录；POSIX 下强制 0700，避免其他用户读取课堂内容。"""
    directory = Path(tempfile.gettempdir()) / "apocnote-video"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        try:
            os.chmod(directory, 0o700)
        except OSError as exc:  # pragma: no cover - 受限文件系统
            logger.warning("无法收紧视频临时目录权限：%s", exc)
    return directory


def _restrict_file(path: Path) -> None:
    if os.name == "nt":
        return
    try:
        os.chmod(path, 0o600)
    except OSError as exc:  # pragma: no cover - 受限文件系统
        logger.warning("无法收紧临时文件权限：%s", exc)


def remove_temp_file(
    path: str | Path,
    *,
    attempts: int = _UNLINK_ATTEMPTS,
    delay: float = _UNLINK_RETRY_DELAY_SECONDS,
) -> bool:
    """删除临时文件；被占用时有限重试，失败只记日志并返回 False。

    Windows 上 ffprobe / FFmpeg 退出后句柄可能短暂仍被占用，
    这里给几次重试机会，避免刚结束的进程把删除打下线。
    """
    if not path:
        return True
    target = Path(path)
    for attempt in range(1, attempts + 1):
        try:
            target.unlink(missing_ok=True)
            return True
        except PermissionError as exc:
            if attempt >= attempts:
                logger.warning(
                    "临时文件仍被占用，重试 %s 次后放弃删除：%s（%s）", attempts, target.name, exc
                )
                return False
            time.sleep(delay)
        except OSError as exc:
            logger.warning("临时文件删除失败 %s：%s", target.name, exc)
            return False
    return False


def cleanup_stale_temp_files(
    max_age_seconds: float = STALE_TEMP_MAX_AGE_SECONDS,
    *,
    directory: Path | None = None,
    now: float | None = None,
) -> int:
    """启动时清理崩溃 / 被 kill 遗留的旧视频与 WAV，返回删除数量。

    只删 mtime 早于阈值的普通文件：当前进程的活跃任务必然比阈值新，
    不会被误删；单个文件失败只记日志，不影响启动。
    """
    target_dir = video_temp_dir() if directory is None else directory
    if not target_dir.is_dir():
        return 0
    cutoff = (time.time() if now is None else now) - max_age_seconds
    try:
        entries = list(target_dir.iterdir())
    except OSError as exc:
        logger.warning("无法扫描视频临时目录 %s：%s", target_dir, exc)
        return 0
    removed = 0
    for entry in entries:
        try:
            if not entry.is_file() or entry.stat().st_mtime >= cutoff:
                continue
            entry.unlink()
            removed += 1
        except OSError as exc:
            logger.warning("启动清理临时文件失败 %s：%s", entry.name, exc)
    return removed


async def _stop_process(proc: asyncio.subprocess.Process) -> None:
    """取消 / 超时后确保子进程退出，再允许调用方删除临时文件。"""
    if proc.returncode is not None:
        return
    try:
        proc.terminate()
    except (ProcessLookupError, OSError):
        pass
    try:
        await asyncio.wait_for(proc.wait(), timeout=_PROCESS_STOP_TIMEOUT_SECONDS)
        return
    except asyncio.TimeoutError:
        pass
    try:
        proc.kill()
    except (ProcessLookupError, OSError):
        pass
    try:
        await proc.wait()
    except (ProcessLookupError, OSError):  # pragma: no cover - Windows 竞态
        pass


async def extract_audio(
    video_path: str,
    output_path: str,
    *,
    ffmpeg_path: str = "ffmpeg",
    timeout_seconds: float = 600.0,
) -> None:
    """用参数数组调用 FFmpeg，提取第一条音轨为单声道 16 kHz 16-bit PCM WAV。

    使用 asyncio 子进程而不是 ``to_thread(subprocess.run)``：协程被取消时可以
    先 terminate / kill 并等待进程真正退出，再让 ``run_video_job`` 清理文件。
    """
    ffmpeg = _resolve_executable(ffmpeg_path)
    if not ffmpeg:
        raise FFmpegNotAvailableError(
            "服务器未安装 FFmpeg，视频音轨提取不可用。请在部署环境安装 FFmpeg 后重试；"
            "音频上传不受影响。"
        )

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-i",
        video_path,
        "-map",
        "0:a:0",
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(output),
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise FFmpegNotAvailableError(
            "服务器未安装 FFmpeg，视频音轨提取不可用。请安装 FFmpeg 后重试。"
        ) from exc
    except OSError as exc:
        raise VideoExtractError("无法启动 FFmpeg，请稍后重试。") from exc

    try:
        _, stderr_bytes = await asyncio.wait_for(
            proc.communicate(), timeout=timeout_seconds
        )
    except asyncio.TimeoutError as exc:
        await _stop_process(proc)
        raise VideoExtractError(
            f"视频音轨提取超时（{int(timeout_seconds)} 秒），请缩短视频或先导出音频。"
        ) from exc
    except asyncio.CancelledError:
        # 先确保 FFmpeg 真正退出，再让上层 finally 删除临时文件。
        await asyncio.shield(_stop_process(proc))
        raise
    except Exception:
        await _stop_process(proc)
        raise

    stderr = (stderr_bytes or b"").decode("utf-8", "replace")
    if proc.returncode != 0:
        logger.warning(
            "FFmpeg 提取失败 code=%s stderr=%s",
            proc.returncode,
            stderr[-500:],
        )
        raise VideoExtractError(
            "无法从视频中提取音轨。请确认视频包含音频轨道，且格式为 MP4 / MOV / M4V / WEBM。"
        )
    if not output.exists() or output.stat().st_size == 0:
        raise VideoExtractError("FFmpeg 未产出有效音频文件，请更换视频后重试。")
    _restrict_file(output)


def _fail(db: Database, job_id: str, code: str, message: str) -> None:
    with db.session_factory() as session:
        job_repository.fail_job(session, job_id, code=code, message=message, stage="extract")
    logger.warning("视频任务失败 job=%s code=%s：%s", job_id, code, message)


def _mark_extracting(db: Database, job_id: str) -> None:
    with db.session_factory() as session:
        job_repository.update_job(
            session,
            job_id,
            status=job_repository.STATUS_EXTRACTING_AUDIO,
            current_stage="extract",
            progress=None,
            stage_percent=None,
        )


def _audio_temp_path(job_id: str) -> str:
    """创建 0600 的空 WAV 占位文件；FFmpeg 带 -y 会直接覆盖它。

    不先 unlink：保留 mkstemp 的私有权限，避免输出文件受 umask 影响变宽。
    """
    directory = video_temp_dir()
    fd, path = tempfile.mkstemp(prefix=f"{job_id}-", suffix=".wav", dir=directory)
    os.close(fd)
    _restrict_file(Path(path))
    return path


async def run_video_job(
    *,
    job_id: str,
    video_path: str,
    db: Database,
    oss: OssClient,
    asr: AsrClient,
    timeout_seconds: float,
    poll_interval_seconds: float,
    signed_url_ttl_seconds: int,
    ffmpeg_path: str = "ffmpeg",
    ffmpeg_timeout_seconds: float = 600.0,
) -> None:
    """提取音轨后复用 run_asr_job；视频文件无论成败都会删除。"""
    audio_path = ""
    extracted = False
    try:
        _mark_extracting(db, job_id)
        audio_path = _audio_temp_path(job_id)
        try:
            async with _EXTRACT_SEMAPHORE:
                await extract_audio(
                    video_path,
                    audio_path,
                    ffmpeg_path=ffmpeg_path,
                    timeout_seconds=ffmpeg_timeout_seconds,
                )
        except (APIError, asyncio.CancelledError):
            raise
        except Exception as exc:
            # 提取阶段的意外异常统一折算成 video_extract_failed，
            # 与「提取成功、下游失败」区分开。
            raise VideoExtractError(
                "视频处理失败，请稍后重试；如果反复失败，请先导出音频后改用课堂音频入口。"
            ) from exc
        extracted = True
        await run_asr_job(
            job_id=job_id,
            temp_path=audio_path,
            object_suffix=".wav",
            content_type="audio/wav",
            db=db,
            oss=oss,
            asr=asr,
            timeout_seconds=timeout_seconds,
            poll_interval_seconds=poll_interval_seconds,
            signed_url_ttl_seconds=signed_url_ttl_seconds,
        )
    except APIError as exc:
        _fail(db, job_id, exc.code, exc.message)
    except asyncio.CancelledError:
        _fail(db, job_id, "job_cancelled", "任务被服务端取消，未完成。")
        raise
    except Exception:
        # 异常原文可能包含服务器临时路径 / 命令行，只写日志，绝不回给前端。
        logger.exception("视频任务未处理异常 job=%s", job_id)
        if extracted:
            _fail(
                db,
                job_id,
                "video_pipeline_failed",
                "音轨已提取，但后续转写 / 笔记生成失败，请稍后重试；如反复失败请重新上传。",
            )
        else:
            _fail(
                db,
                job_id,
                "video_extract_failed",
                "视频处理失败，请稍后重试；如果反复失败，请先导出音频后改用课堂音频入口。",
            )
    finally:
        # 删除可能因 Windows 句柄占用而重试 sleep；放到线程里，避免阻塞事件循环。
        def _cleanup() -> None:
            for path in (video_path, audio_path):
                if path:
                    remove_temp_file(path)

        await asyncio.to_thread(_cleanup)


__all__ = [
    "VIDEO_EXTENSIONS",
    "VIDEO_MIME_BY_EXT",
    "cleanup_stale_temp_files",
    "extract_audio",
    "ffmpeg_available",
    "ffprobe_available",
    "probe_video_duration",
    "remove_temp_file",
    "run_video_job",
    "validate_video",
    "video_content_type",
    "video_temp_dir",
    "video_tools_available",
]
