"""第四阶段：OSS + Paraformer 北京 + 持久化任务 + 笔记/课堂题目整链测试。

所有云调用都在测试内用内存替身 / httpx.MockTransport 完成；
真实 OSS / 百炼验证请用 scripts/live_check_phase4.py（缺密钥时输出 SKIPPED）。
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Optional

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.database import Database
from app.main import create_app
from app.services import job_repository
from app.services.asr_pipeline import run_asr_job
from app.services.asr_service import AsrResultFile, AsrTaskSnapshot, ParaformerService, map_transcription_payload
from app.services.errors import ASRResponseInvalidError
from app.services.oss_service import OssService, build_object_key
from app.tests.conftest import FAKE_DRAFT, GENERATE_BODY

ASR_ENV = dict(
    oss_access_key_id="fake-oss-ak-for-tests",
    oss_access_key_secret="fake-oss-secret-for-tests",
    oss_endpoint="https://oss-cn-beijing.aliyuncs.com",
    oss_bucket="apocnote-test-private",
    oss_region="cn-beijing",
    bailian_api_key="sk-bailian-beijing-fake-for-tests",
    bailian_workspace_id="ws-beijing-test",
)

RESULT_PAYLOAD: dict[str, Any] = {
    "properties": {"original_duration_in_milliseconds": 12500},
    "transcripts": [
        {
            "text": "同学们好，今天我们学习函数的极限。先看 x 趋近于 0 时 sin x 除以 x 的极限。",
            "sentences": [
                {
                    "begin_time": 0,
                    "end_time": 3500,
                    "text": "同学们好，今天我们学习函数的极限。",
                    "speaker_id": 1,
                },
                {
                    "begin_time": 3500,
                    "end_time": 12500,
                    "text": "先看 x 趋近于 0 时 sin x 除以 x 的极限。",
                    "speaker_id": 2,
                },
            ],
        }
    ],
}


class FakeOss:
    def __init__(self) -> None:
        self.uploads: list[tuple[str, str, str]] = []
        self.signed: list[tuple[str, int]] = []
        self.deleted: list[str] = []
        self.upload_error: Optional[Exception] = None
        self.delete_error: Optional[Exception] = None

    def upload_file(self, local_path: str, object_key: str, content_type: str) -> None:
        if self.upload_error:
            raise self.upload_error
        data = Path(local_path).read_bytes()
        self.uploads.append((object_key, content_type, data.decode("latin-1")))

    def signed_url(self, object_key: str, expires_seconds: int) -> str:
        self.signed.append((object_key, expires_seconds))
        return f"https://apocnote-test-private.oss-cn-beijing.aliyuncs.com/{object_key}?Signature=fake"

    def delete_object(self, object_key: str) -> None:
        if self.delete_error:
            raise self.delete_error
        self.deleted.append(object_key)


class FakeAsr:
    def __init__(self, snapshots: Optional[list[AsrTaskSnapshot]] = None, payload: Optional[dict[str, Any]] = None) -> None:
        self.snapshots = list(snapshots or [])
        self.payload = payload if payload is not None else RESULT_PAYLOAD
        self.submitted: list[str] = []
        self.fetched: list[str] = []
        self.downloaded: list[str] = []
        self.closed = False
        self.submit_error: Optional[Exception] = None

    async def submit(self, file_url: str) -> str:
        if self.submit_error:
            raise self.submit_error
        self.submitted.append(file_url)
        return "task-beijing-1"

    async def fetch(self, task_id: str) -> AsrTaskSnapshot:
        self.fetched.append(task_id)
        if self.snapshots:
            index = min(len(self.fetched) - 1, len(self.snapshots) - 1)
            return self.snapshots[index]
        return AsrTaskSnapshot(
            task_id=task_id,
            status="SUCCEEDED",
            results=[
                AsrResultFile(
                    subtask_status="SUCCEEDED",
                    transcription_url="https://oss-result.example/transcript.json",
                )
            ],
        )

    async def download_transcript(self, url: str) -> dict[str, Any]:
        self.downloaded.append(url)
        return self.payload

    async def aclose(self) -> None:
        self.closed = True


def make_asr_client(settings_factory, stub, oss: FakeOss, asr: FakeAsr, **overrides: Any) -> TestClient:
    conf = settings_factory(**{**ASR_ENV, **overrides})
    app = create_app(conf, transport=stub.transport, oss_service=oss, asr_service=asr)
    client = TestClient(app)
    client.__enter__()
    return client


def post_audio(
    client: TestClient,
    *,
    name: str = "物理第16章.mp3",
    content: bytes = b"ID3-fake-mp3-bytes",
    mime: str = "audio/mpeg",
    meta: Optional[dict[str, Any]] = None,
) -> httpx.Response:
    payload = meta if meta is not None else {"name": name, "size": len(content), "type": mime, "kind": "audio", "duration": 12.5}
    return client.post(
        "/api/v1/asr",
        files={"file": (name, content, mime)},
        data={"meta": json.dumps(payload, ensure_ascii=False), "hint": "zh-CN:高等数学"},
    )


# ------------------------------------------------------------------ 配置


def test_default_is_beijing_paraformer_v2() -> None:
    conf = Settings()
    assert conf.bailian_region == "cn-beijing"
    assert conf.paraformer_model == "paraformer-v2"
    assert "paraformer-v2" in conf.paraformer_model


def test_other_region_is_rejected_loudly() -> None:
    with pytest.raises(ValidationError):
        Settings(bailian_region="cn-shanghai")


def test_workspace_id_must_not_be_invented() -> None:
    with pytest.raises(ValidationError):
        Settings(bailian_workspace_id="bad space id/../x")
    conf = Settings(bailian_workspace_id="ws-real-123")
    assert conf.bailian_base_url == "https://ws-real-123.cn-beijing.maas.aliyuncs.com"


def test_oss_and_bailian_are_configured_separately() -> None:
    conf = Settings(**ASR_ENV)
    assert conf.oss_configured and conf.bailian_configured and conf.asr_configured
    # OSS 地域独立：百炼固定北京，不代表 OSS 自动改地域
    assert conf.oss_region == "cn-beijing"
    assert conf.bailian_base_url == "https://ws-beijing-test.cn-beijing.maas.aliyuncs.com"


def test_secrets_never_leak_in_health_or_root(settings_factory, stub) -> None:
    client = make_asr_client(settings_factory, stub, FakeOss(), FakeAsr())
    try:
        for path in ("/api/v1/health", "/"):
            response = client.get(path)
            assert response.status_code == 200
            assert "fake-oss-ak-for-tests" not in response.text
            assert "fake-oss-secret-for-tests" not in response.text
            assert "sk-bailian-beijing-fake-for-tests" not in response.text
        body = client.get("/api/v1/health").json()["asr"]
        assert body["region"] == "cn-beijing"
        assert body["model"] == "paraformer-v2"
        assert body["requestBaseUrl"] == "https://ws-beijing-test.cn-beijing.maas.aliyuncs.com"
        assert body["configured"] is True
    finally:
        client.__exit__(None, None, None)


# ------------------------------------------------------------------ OSS 配置与上传


def test_asr_requires_oss_configuration(settings_factory, stub) -> None:
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(
        settings_factory, stub, oss, asr,
        oss_access_key_id="", oss_access_key_secret="", oss_endpoint="", oss_bucket="",
    )
    try:
        response = post_audio(client)
        assert response.status_code == 503
        body = response.json()["error"]
        assert body["code"] == "oss_not_configured"
        assert "OSS_" in body["message"]
        assert not oss.uploads and not asr.submitted
    finally:
        client.__exit__(None, None, None)


def test_asr_requires_beijing_bailian_configuration(settings_factory, stub) -> None:
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(
        settings_factory, stub, oss, asr,
        bailian_api_key="", bailian_workspace_id="",
    )
    try:
        response = post_audio(client)
        assert response.status_code == 503
        error = response.json()["error"]
        assert error["code"] == "paraformer_not_configured"
        assert "BAILIAN_API_KEY" in error["message"] and "BAILIAN_WORKSPACE_ID" in error["message"]
        assert not oss.uploads and not asr.submitted
    finally:
        client.__exit__(None, None, None)


def test_object_key_is_random_and_does_not_contain_filename() -> None:
    key = build_object_key(".mp3")
    assert key.startswith("apocnote/asr/") and key.endswith(".mp3")
    assert "物理" not in key and "第16章" not in key
    assert len(key.split("/")[-1]) == 32 + len(".mp3")


def test_oss_service_uses_private_signed_url(monkeypatch, settings_factory) -> None:
    calls: list[tuple[str, Any]] = []

    class FakeBucket:
        def __init__(self, auth, endpoint, bucket, **kwargs):
            calls.append(("init", (endpoint, bucket, kwargs)))

        def put_object_from_file(self, key, filename, headers=None):
            calls.append(("upload", (key, filename, headers)))

        def sign_url(self, method, key, expires, slash_safe=False):
            calls.append(("sign", (method, key, expires, slash_safe)))
            return "https://signed.example/audio"

        def delete_object(self, key):
            calls.append(("delete", key))

    monkeypatch.setattr("app.services.oss_service.oss2.Auth", lambda ak, sk: ("auth", ak, sk))
    monkeypatch.setattr("app.services.oss_service.oss2.Bucket", FakeBucket)
    conf = settings_factory(**ASR_ENV)
    service = OssService(conf)
    service.upload_file("/tmp/fake.mp3", "apocnote/asr/abc.mp3", "audio/mpeg")
    url = service.signed_url("apocnote/asr/abc.mp3", 900)
    service.delete_object("apocnote/asr/abc.mp3")
    assert url == "https://signed.example/audio"
    assert ("init", ("https://oss-cn-beijing.aliyuncs.com", "apocnote-test-private", {"region": "cn-beijing"})) in calls
    assert ("sign", ("GET", "apocnote/asr/abc.mp3", 900, True)) in calls


# ------------------------------------------------------------------ 上传成功 / 全链路


def test_upload_success_runs_asr_and_persists_job(settings_factory, stub) -> None:
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(settings_factory, stub, oss, asr)
    try:
        response = post_audio(client, content=b"ID3-fake-content-123")
        assert response.status_code == 202, response.text
        created = response.json()
        assert created["status"] == "uploaded"
        job_id = created["jobId"]

        # 后台任务已完成：ASR 成功 → generating_note
        job = client.get(f"/api/v1/jobs/{job_id}").json()
        assert job["status"] == "generating_note"
        assert job["currentStage"] == "note"
        assert job["originalFilename"] == "物理第16章.mp3"
        assert job["fileSize"] == len(b"ID3-fake-content-123")
        assert job["fileType"] == "audio/mpeg"
        assert "progress" not in job  # 上游没有精确百分比 → 不编造
        assert "errorCode" not in job

        # OSS 上传 + 有限期签名 + 清理
        assert len(oss.uploads) == 1
        key, content_type, data = oss.uploads[0]
        assert key.startswith("apocnote/asr/") and key.endswith(".mp3")
        assert content_type == "audio/mpeg" and data == "ID3-fake-content-123"
        assert oss.signed and oss.signed[0][1] == 900
        assert oss.deleted == [key]

        # 转写结果契约：秒、speaker_1、完整两段
        transcript = client.get(f"/api/v1/jobs/{job_id}/transcript").json()
        assert set(transcript) == {"text", "duration", "segments"}
        assert transcript["duration"] == 12.5
        assert [s["start"] for s in transcript["segments"]] == [0.0, 3.5]
        assert [s["end"] for s in transcript["segments"]] == [3.5, 12.5]
        assert [s["speaker"] for s in transcript["segments"]] == ["speaker_1", "speaker_2"]
        assert "函数的极限" in transcript["text"]
        # 临时文件必须删除
        assert not list((Path("/tmp") / "apocnote-asr").glob(f"{job_id}-*"))
    finally:
        client.__exit__(None, None, None)


def test_full_chain_generate_note_then_questions(settings_factory, stub) -> None:
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(settings_factory, stub, oss, asr)
    try:
        job_id = post_audio(client).json()["jobId"]
        transcript = client.get(f"/api/v1/jobs/{job_id}/transcript").json()

        stub.queue_draft(FAKE_DRAFT)
        body = dict(GENERATE_BODY)
        body["transcript"] = transcript
        body["jobId"] = job_id
        response = client.post("/api/v1/notes/generate", json=body)
        assert response.status_code == 200, response.text
        note = response.json()
        assert note["classQuestions"] == []
        assert client.get(f"/api/v1/jobs/{job_id}").json()["status"] == "extracting_questions"
        assert client.get(f"/api/v1/jobs/{job_id}").json()["noteId"] == note["id"]

        question = {
            "question_id": "q-1",
            "question_type": "计算题",
            "question_source": "课堂例题",
            "question_content": "求 x 趋近于 0 时 sin x / x 的极限。",
            "options": [],
            "answer": "1",
            "solution": None,
            "source_time": "00:00:03",
            "source_start": 3.5,
            "confidence": "high",
            "needs_review": False,
            "evidence": "先看 x 趋近于 0 时 sin x 除以 x 的极限。",
        }
        patched = client.patch(
            f"/api/v1/notes/{note['id']}",
            json={"jobId": job_id, "classQuestions": [question]},
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["classQuestions"] == [question]
        job = client.get(f"/api/v1/jobs/{job_id}").json()
        assert job["status"] == "completed" and job["progress"] == 100
        # 入库后重新读取，题目与 null 语义稳定
        again = client.get(f"/api/v1/notes/{note['id']}").json()
        assert again["classQuestions"][0]["answer"] == "1"
        assert again["classQuestions"][0]["solution"] is None
    finally:
        client.__exit__(None, None, None)


def test_generate_note_is_idempotent_for_same_job(settings_factory, stub) -> None:
    """刷新 / 重试不得把同一段音频生成第二份笔记。"""
    oss, asr = FakeOss(), FakeAsr()
    client = make_asr_client(settings_factory, stub, oss, asr)
    try:
        job_id = post_audio(client).json()["jobId"]
        transcript = client.get(f"/api/v1/jobs/{job_id}/transcript").json()
        body = dict(GENERATE_BODY)
        body["transcript"] = transcript
        body["jobId"] = job_id

        stub.queue_draft(FAKE_DRAFT)
        first = client.post("/api/v1/notes/generate", json=body)
        assert first.status_code == 200, first.text
        calls_after_first = len(stub.calls)
        note_id = first.json()["id"]

        # 同一 jobId 再发一次：必须复用已有笔记，且不再调用 AI
        second = client.post("/api/v1/notes/generate", json=body)
        assert second.status_code == 200, second.text
        assert second.json()["id"] == note_id
        assert second.headers.get("X-ApocNote-Job-Id") == job_id
        assert len(stub.calls) == calls_after_first, "重复请求不应该再次调用 AI"

        # 题目回存完成后再次调用，依旧复用同一份笔记
        client.patch(f"/api/v1/notes/{note_id}", json={"jobId": job_id, "classQuestions": []})
        third = client.post("/api/v1/notes/generate", json=body)
        assert third.status_code == 200, third.text
        assert third.json()["id"] == note_id
        assert len(stub.calls) == calls_after_first
        assert client.get(f"/api/v1/jobs/{job_id}").json()["status"] == "completed"
    finally:
        client.__exit__(None, None, None)


# ------------------------------------------------------------------ 失败路径


def test_asr_task_failure_marks_job_failed(settings_factory, stub) -> None:
    oss = FakeOss()
    asr = FakeAsr(
        snapshots=[
            AsrTaskSnapshot(
                task_id="task-beijing-1",
                status="FAILED",
                results=[
                    AsrResultFile(
                        subtask_status="FAILED",
                        code="InvalidFile.DownloadFailed",
                        message="download audio failed",
                    )
                ],
            )
        ]
    )
    client = make_asr_client(settings_factory, stub, oss, asr)
    try:
        job_id = post_audio(client).json()["jobId"]
        job = client.get(f"/api/v1/jobs/{job_id}").json()
        assert job["status"] == "failed"
        assert job["errorCode"] == "asr_task_failed"
        assert "InvalidFile.DownloadFailed" in job["errorMessage"]
        assert client.get(f"/api/v1/jobs/{job_id}/transcript").status_code == 409
        assert oss.deleted, "终态失败也要清理 OSS 临时音频"
    finally:
        client.__exit__(None, None, None)


def test_subtask_failure_is_not_treated_as_success(settings_factory, stub) -> None:
    oss, asr = FakeOss(), FakeAsr(
        snapshots=[
            AsrTaskSnapshot(
                task_id="task-beijing-1",
                status="SUCCEEDED",
                results=[
                    AsrResultFile(
                        subtask_status="FAILED",
                        code="AudioDecodeFailed",
                        message="bad audio",
                    )
                ],
            )
        ]
    )
    client = make_asr_client(settings_factory, stub, oss, asr)
    try:
        job_id = post_audio(client).json()["jobId"]
        job = client.get(f"/api/v1/jobs/{job_id}").json()
        assert job["status"] == "failed" and job["errorCode"] == "asr_task_failed"
        assert "AudioDecodeFailed" in job["errorMessage"]
    finally:
        client.__exit__(None, None, None)


def test_empty_asr_transcript_is_failed_not_faked(settings_factory, stub) -> None:
    oss = FakeOss()
    asr = FakeAsr(payload={"properties": {"original_duration_in_milliseconds": 0}, "transcripts": [{"text": "", "sentences": []}]})
    client = make_asr_client(settings_factory, stub, oss, asr)
    try:
        job_id = post_audio(client).json()["jobId"]
        job = client.get(f"/api/v1/jobs/{job_id}").json()
        assert job["status"] == "failed" and job["errorCode"] == "asr_empty_transcript"
        assert client.get(f"/api/v1/jobs/{job_id}/transcript").status_code == 409
    finally:
        client.__exit__(None, None, None)


def test_missing_timestamp_is_rejected_not_invented() -> None:
    payload = {
        "properties": {"original_duration_in_milliseconds": 5000},
        "transcripts": [
            {"text": "一句话", "sentences": [{"text": "一句话", "speaker_id": 1}]}
        ],
    }
    with pytest.raises(ASRResponseInvalidError):
        map_transcription_payload(payload)


def test_oss_upload_failure_marks_job_failed(settings_factory, stub) -> None:
    oss = FakeOss()
    oss.upload_error = RuntimeError("network down")
    asr = FakeAsr()
    client = make_asr_client(settings_factory, stub, oss, asr)
    try:
        job_id = post_audio(client).json()["jobId"]
        job = client.get(f"/api/v1/jobs/{job_id}").json()
        assert job["status"] == "failed" and job["errorCode"] == "oss_upload_failed"
        assert not asr.submitted
    finally:
        client.__exit__(None, None, None)


def test_oss_delete_failure_does_not_invalidate_transcript(settings_factory, stub) -> None:
    oss = FakeOss()
    oss.delete_error = RuntimeError("oss delete timeout")
    asr = FakeAsr()
    client = make_asr_client(settings_factory, stub, oss, asr)
    try:
        job_id = post_audio(client).json()["jobId"]
        job = client.get(f"/api/v1/jobs/{job_id}").json()
        assert job["status"] == "generating_note"
        assert client.get(f"/api/v1/jobs/{job_id}/transcript").status_code == 200
    finally:
        client.__exit__(None, None, None)


# ------------------------------------------------------------------ 格式 / 大小 / 持久化


def test_video_is_rejected_in_real_mode(settings_factory, stub) -> None:
    client = make_asr_client(settings_factory, stub, FakeOss(), FakeAsr())
    try:
        response = post_audio(client, name="lecture.mp4", content=b"fake-mp4", mime="video/mp4")
        assert response.status_code == 415
        assert response.json()["error"]["code"] == "unsupported_audio_format"
    finally:
        client.__exit__(None, None, None)


def test_declared_over_limit_is_rejected(settings_factory, stub) -> None:
    client = make_asr_client(settings_factory, stub, FakeOss(), FakeAsr())
    try:
        too_big = 2 * 1024 * 1024 * 1024 + 1
        response = post_audio(
            client,
            meta={"name": "big.mp3", "size": too_big, "type": "audio/mpeg", "kind": "audio", "duration": 100},
        )
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "audio_file_too_large"
    finally:
        client.__exit__(None, None, None)


def test_job_records_survive_new_session(settings_factory, stub) -> None:
    oss, asr = FakeOss(), FakeAsr()
    conf = settings_factory(**ASR_ENV)
    first = TestClient(create_app(conf, transport=stub.transport, oss_service=oss, asr_service=asr))
    first.__enter__()
    job_id = post_audio(first).json()["jobId"]
    # 直接读第二个 Session，模拟「另一个请求 / 进程重连同一个 SQLite」
    with first.app.state.db.session_factory() as session:
        record = job_repository.get_job(session, job_id)
        assert record is not None and record.transcript
        assert record.status == "generating_note"
    first.__exit__(None, None, None)


def test_restart_marks_inflight_job_failed(settings_factory, stub) -> None:
    oss, asr = FakeOss(), FakeAsr()
    conf = settings_factory(**ASR_ENV)
    first = TestClient(create_app(conf, transport=stub.transport, oss_service=oss, asr_service=asr))
    first.__enter__()
    with first.app.state.db.session_factory() as session:
        job_repository.create_job(session, "job_inflight01", original_filename="x.mp3")
        job_repository.update_job(
            session,
            "job_inflight01",
            status=job_repository.STATUS_TRANSCRIBING,
            oss_object_key="apocnote/asr/orphan.mp3",
        )
    first.__exit__(None, None, None)

    second = TestClient(create_app(conf, transport=stub.transport, oss_service=oss, asr_service=asr))
    second.__enter__()
    try:
        job = second.get("/api/v1/jobs/job_inflight01").json()
        assert job["status"] == "failed"
        assert job["errorCode"] == "server_restarted"
        # 启动时顺手清理残留 OSS 对象
        assert "apocnote/asr/orphan.mp3" in oss.deleted
    finally:
        second.__exit__(None, None, None)


def test_unknown_job_and_unready_transcript(settings_factory, stub) -> None:
    client = make_asr_client(settings_factory, stub, FakeOss(), FakeAsr())
    try:
        assert client.get("/api/v1/jobs/job_missing").status_code == 404
        assert client.get("/api/v1/jobs/job_missing/transcript").status_code == 404
    finally:
        client.__exit__(None, None, None)


# ------------------------------------------------------------------ Paraformer 服务 / SDK


def test_paraformer_service_hits_beijing_workspace_domain(settings_factory) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/services/audio/asr/transcription"):
            return httpx.Response(
                200,
                json={"output": {"task_id": "task-beijing-1", "task_status": "PENDING"}, "request_id": "r1"},
            )
        if "/tasks/" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "output": {
                        "task_id": "task-beijing-1",
                        "task_status": "SUCCEEDED",
                        "results": [
                            {
                                "subtask_status": "SUCCEEDED",
                                "transcription_url": "https://oss-result.example/r.json",
                            }
                        ],
                    },
                    "request_id": "r2",
                },
            )
        return httpx.Response(404, json={"code": "NotFound", "message": "no"})

    conf = settings_factory(**ASR_ENV)
    service = ParaformerService(conf, http_transport=httpx.MockTransport(handler))

    async def run() -> None:
        task_id = await service.submit("https://bucket.example/audio.mp3?Signature=x")
        assert task_id == "task-beijing-1"
        snapshot = await service.fetch(task_id)
        assert snapshot.status == "SUCCEEDED" and snapshot.results[0].transcription_url
        await service.aclose()

    asyncio.run(run())

    submit = requests[0]
    assert submit.method == "POST"
    assert str(submit.url) == "https://ws-beijing-test.cn-beijing.maas.aliyuncs.com/api/v1/services/audio/asr/transcription"
    assert submit.headers["authorization"] == "Bearer sk-bailian-beijing-fake-for-tests"
    assert submit.headers["x-dashscope-async"] == "enable"
    body = json.loads(submit.content)
    assert body["model"] == "paraformer-v2"
    assert body["input"]["file_urls"] == ["https://bucket.example/audio.mp3?Signature=x"]
    assert body["parameters"]["timestamp_alignment_enabled"] is True
    assert body["parameters"]["language_hints"] == ["zh", "en"]
    assert body["parameters"]["diarization_enabled"] is True
    query = requests[1]
    assert query.url.host == "ws-beijing-test.cn-beijing.maas.aliyuncs.com"
    assert query.url.path == "/api/v1/tasks/task-beijing-1"


def test_paraformer_auth_error_maps_to_asr_auth(settings_factory) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"code": "InvalidApiKey", "message": "bad key"})

    conf = settings_factory(**ASR_ENV)
    service = ParaformerService(conf, http_transport=httpx.MockTransport(handler))

    async def run() -> None:
        from app.services.errors import ASRAuthError

        with pytest.raises(ASRAuthError):
            await service.submit("https://bucket.example/audio.mp3")
        await service.aclose()

    asyncio.run(run())


@pytest.mark.asyncio
async def test_pipeline_timeout_uses_configured_interval(tmp_path: Path, settings_factory) -> None:
    conf = settings_factory(**ASR_ENV, paraformer_timeout_seconds=60)
    db = Database(conf.database_url)
    db.create_all()
    with db.session_factory() as session:
        job_repository.create_job(session, "job_timeout01", original_filename="x.mp3")
    audio = tmp_path / "x.mp3"
    audio.write_bytes(b"fake")

    class TimeoutAsr(FakeAsr):
        async def fetch(self, task_id: str) -> AsrTaskSnapshot:
            return AsrTaskSnapshot(task_id=task_id, status="PENDING")

    class OkOss(FakeOss):
        pass

    clock = {"now": 0.0}

    async def fake_sleep(seconds: float) -> None:
        clock["now"] += seconds

    await run_asr_job(
        job_id="job_timeout01",
        temp_path=str(audio),
        object_suffix=".mp3",
        content_type="audio/mpeg",
        db=db,
        oss=OkOss(),
        asr=TimeoutAsr(),
        timeout_seconds=60,
        poll_interval_seconds=5,
        signed_url_ttl_seconds=900,
        sleep=fake_sleep,
        clock=lambda: clock["now"],
    )
    with db.session_factory() as session:
        record = job_repository.get_job(session, "job_timeout01")
        assert record is not None
        assert record.status == "failed" and record.error_code == "asr_timeout"
        assert "60 秒" in (record.error_message or "")
    db.dispose()