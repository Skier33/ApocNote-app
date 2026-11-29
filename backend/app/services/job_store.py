"""任务状态登记（第二阶段：进程内，无队列）。

只提供 GET /jobs/{job_id} 需要的数据结构：状态、阶段、进度、日志、错误、关联笔记。
第三阶段接入 Paraformer ASR 时，把这里换成「数据库任务表 + 真实队列」即可，
接口形状（JobView）保持不变，前端无需改动。
"""

from __future__ import annotations

import time
from collections import OrderedDict
from threading import RLock
from typing import Any, Optional

from ..models.schemas import JobView

DEFAULT_CAPACITY = 200


def _now_ms() -> int:
    return int(time.time() * 1000)


class JobStore:
    def __init__(self, capacity: int = DEFAULT_CAPACITY) -> None:
        self._capacity = capacity
        self._lock = RLock()
        self._jobs: "OrderedDict[str, dict[str, Any]]" = OrderedDict()

    def create(self, job_id: str, *, kind: str = "note_generate", note_id: Optional[str] = None) -> JobView:
        now = _now_ms()
        with self._lock:
            self._jobs[job_id] = {
                "job_id": job_id,
                "kind": kind,
                "status": "running",
                "stage_index": 2,  # analyze：正在调用模型整理笔记
                "percent": 25,
                "stage_percent": 10,
                "logs": [],
                "error": None,
                "note_id": note_id,
                "created_at": now,
                "updated_at": now,
            }
            self._jobs.move_to_end(job_id)
            while len(self._jobs) > self._capacity:
                self._jobs.popitem(last=False)
        return self.view(job_id)  # type: ignore[return-value]

    def update(self, job_id: str, **fields: Any) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            logs = fields.pop("log", None)
            job.update(fields)
            if logs is not None:
                job["logs"].append(logs)
            job["updated_at"] = _now_ms()

    def succeed(self, job_id: str, note_id: str) -> None:
        self.update(job_id, status="success", stage_index=4, percent=100, stage_percent=100, note_id=note_id, log="笔记生成完成")

    def fail(self, job_id: str, message: str) -> None:
        self.update(job_id, status="error", error=message, log=f"失败：{message}")

    def get(self, job_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None

    def view(self, job_id: str) -> Optional[JobView]:
        job = self.get(job_id)
        return JobView(**job) if job else None

    def clear(self) -> None:
        with self._lock:
            self._jobs.clear()


job_store = JobStore()
