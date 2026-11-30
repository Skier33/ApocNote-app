"""Qwen 配置来源与「没密钥就不许假装成功」（补充修复任务 1）。

覆盖：进程环境变量 > backend/.env > 代码默认值 的优先级、
.env.example 不含真实密钥、缺密钥时的 503 与零写入、
health / 错误信息不泄露密钥、生产装配路径没有 Mock 分支、
以及 scripts/live_check.py 在无密钥时必须如实输出 SKIPPED。
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import BACKEND_DIR, Settings, get_settings
from app.main import create_app
from app.services.errors import QwenNotConfiguredError
from app.services.qwen_service import QwenClient
from app.tests.conftest import GENERATE_BODY

FAKE_KEY = "sk-ThisIsAFakeKeyForTestsOnly-0123456789"


def point_env_file(monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
    """把 Settings 的 .env 指向临时文件（不改用户机器上的任何配置）。"""
    monkeypatch.setitem(Settings.model_config, "env_file", path)
    for name in (
        "AI_PROVIDER",
        "DASHSCOPE_API_KEY",
        "DASHSCOPE_BASE_URL",
        "QWEN_MODEL",
        "DEEPSEEK_API_KEY",
        "DEEPSEEK_BASE_URL",
        "DEEPSEEK_MODEL",
        "CORS_ORIGINS",
        "PARAFORMER_LANGUAGE_HINTS",
    ):
        monkeypatch.delenv(name, raising=False)


# ------------------------------------------------------------------ 优先级


def test_process_env_beats_dotenv_beats_default(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("DASHSCOPE_API_KEY=sk-from-dotenv\nQWEN_MODEL=qwen-from-dotenv\n", encoding="utf-8")
    point_env_file(monkeypatch, dotenv)

    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-from-process-env")
    conf = Settings()
    assert conf.dashscope_api_key == "sk-from-process-env", "进程环境变量必须压过 .env"
    assert conf.qwen_model == "qwen-from-dotenv", "没被环境变量覆盖的项仍从 .env 读"

    monkeypatch.delenv("DASHSCOPE_API_KEY")
    assert Settings().dashscope_api_key == "sk-from-dotenv", "只有 .env 时应当读到 .env"

    point_env_file(monkeypatch, tmp_path / "missing.env")
    assert Settings().dashscope_api_key == "", "两边都没有就回落到默认值（空）"


def test_case_insensitive_names_and_base_url_join(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    point_env_file(monkeypatch, tmp_path / "missing.env")
    monkeypatch.setenv("dashscope_api_key", "sk-lower-case-name")
    monkeypatch.setenv("DASHSCOPE_BASE_URL", "https://example.test/compatible-mode/v1/")
    conf = Settings()
    assert conf.dashscope_api_key == "sk-lower-case-name"
    # 末尾多余的斜杠不能拼出 //chat/completions
    assert conf.chat_completions_url == "https://example.test/compatible-mode/v1/chat/completions"


def test_get_settings_is_the_same_object_the_app_uses() -> None:
    assert get_settings() is get_settings(), "配置应只解析一次，脚本与接口读到的必须一致"


# ------------------------------------------------------------------ .env.example


def test_env_example_ships_no_real_secret() -> None:
    raw = (BACKEND_DIR / ".env.example").read_text(encoding="utf-8")
    values = {
        line.split("=", 1)[0].strip(): line.split("=", 1)[1].strip()
        for line in raw.splitlines()
        if "=" in line and not line.strip().startswith("#")
    }
    assert values.get("DASHSCOPE_API_KEY") == "", "示例文件里的密钥位必须是空的"
    assert values.get("DEEPSEEK_API_KEY") == "", "DeepSeek 密钥位同样必须是空的"
    assert "sk-" not in raw, "示例文件不允许出现任何像密钥的串"
    assert values.get("QWEN_MODEL") == "qwen-plus"
    assert values.get("AI_PROVIDER") == "qwen", "默认仍是 qwen，切 DeepSeek 需要显式改这一行"
    assert values.get("DEEPSEEK_BASE_URL") == "https://api.deepseek.com"


def test_local_env_is_not_committed() -> None:
    """backend/.env 若存在，必须被 backend/.gitignore 排除。"""
    ignore = (BACKEND_DIR / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in ignore.splitlines()


# ------------------------------------------------------------------ 列表配置解析（P0）


def load_with_dotenv(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, text: str) -> Settings:
    dotenv = tmp_path / ".env"
    dotenv.write_text(text, encoding="utf-8")
    point_env_file(monkeypatch, dotenv)
    return Settings()


def test_env_example_loads_as_is(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """复制 .env.example 为 .env 后必须能直接启动，不能被列表字段卡住。"""
    text = (BACKEND_DIR / ".env.example").read_text(encoding="utf-8")
    conf = load_with_dotenv(monkeypatch, tmp_path, text)
    assert conf.cors_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]
    assert conf.paraformer_language_hints == ["zh", "en"]
    assert conf.ai_provider == "qwen"
    assert conf.ai_configured is False, "示例文件没有密钥，必须如实未配置"


def test_cors_origins_accepts_comma_separated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    conf = load_with_dotenv(
        monkeypatch,
        tmp_path,
        "CORS_ORIGINS=http://localhost:5173, http://192.168.1.100:5173\n",
    )
    assert conf.cors_origins == ["http://localhost:5173", "http://192.168.1.100:5173"]


def test_cors_origins_accepts_json_array(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    conf = load_with_dotenv(
        monkeypatch,
        tmp_path,
        'CORS_ORIGINS=["http://localhost:5173", "http://192.168.1.100:5173"]\n',
    )
    assert conf.cors_origins == ["http://localhost:5173", "http://192.168.1.100:5173"]


def test_cors_origins_blank_falls_back_to_local_defaults(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    conf = load_with_dotenv(monkeypatch, tmp_path, "CORS_ORIGINS=\n")
    assert conf.cors_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_cors_origins_dedupes_and_drops_blanks(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    conf = load_with_dotenv(
        monkeypatch,
        tmp_path,
        "CORS_ORIGINS=http://localhost:5173, ,http://localhost:5173,http://127.0.0.1:5173\n",
    )
    assert conf.cors_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_language_hints_accepts_comma_and_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    comma = load_with_dotenv(monkeypatch, tmp_path, "PARAFORMER_LANGUAGE_HINTS=zh,en,ja\n")
    assert comma.paraformer_language_hints == ["zh", "en", "ja"]

    js = load_with_dotenv(monkeypatch, tmp_path, 'PARAFORMER_LANGUAGE_HINTS=["zh", "ja"]\n')
    assert js.paraformer_language_hints == ["zh", "ja"]


def test_language_hints_blank_falls_back_to_zh_en(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    conf = load_with_dotenv(monkeypatch, tmp_path, "PARAFORMER_LANGUAGE_HINTS=\n")
    assert conf.paraformer_language_hints == ["zh", "en"]


def test_process_env_beats_dotenv_for_list_fields(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("CORS_ORIGINS=http://from-dotenv:5173\n", encoding="utf-8")
    point_env_file(monkeypatch, dotenv)
    monkeypatch.setenv("CORS_ORIGINS", "http://from-process:5173,http://phone:5173")
    assert Settings().cors_origins == ["http://from-process:5173", "http://phone:5173"]


def test_invalid_cors_json_reports_the_field_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with pytest.raises(ValidationError) as excinfo:
        load_with_dotenv(monkeypatch, tmp_path, "CORS_ORIGINS=[http://broken,]\n")
    message = str(excinfo.value)
    assert "CORS_ORIGINS" in message
    assert "JSON" in message or "json" in message


def test_json_array_must_contain_only_strings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with pytest.raises(ValidationError) as excinfo:
        load_with_dotenv(monkeypatch, tmp_path, "CORS_ORIGINS=[1, 2]\n")
    assert "CORS_ORIGINS" in str(excinfo.value)


# ------------------------------------------------------------------ 缺密钥的行为


def test_missing_key_blocks_the_client_before_any_request() -> None:
    client = QwenClient(Settings(dashscope_api_key="   "))
    with pytest.raises(QwenNotConfiguredError):
        client.require_configured()


def test_unconfigured_health_reports_missing_without_leaking(make_client) -> None:
    client = make_client(dashscope_api_key="")
    body = client.get("/api/v1/health").json()
    assert body["status"] == "degraded"
    assert body["qwen"] == {
        "configured": False,
        "model": "qwen-plus",
        "baseUrl": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "keySource": "missing",
        "keyFingerprint": None,
    }


def test_configured_health_only_shows_a_fingerprint(make_client) -> None:
    client = make_client(dashscope_api_key=FAKE_KEY)
    response = client.get("/api/v1/health")
    body = response.json()["qwen"]
    assert body["configured"] is True and body["keySource"] == "environment"
    assert body["keyFingerprint"] == "sha256:" + hashlib.sha256(FAKE_KEY.encode()).hexdigest()[:12]
    assert FAKE_KEY not in response.text, "接口响应里出现了密钥原文"


def test_error_messages_never_contain_the_key(make_client) -> None:
    client = make_client(dashscope_api_key="")
    response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "qwen_not_configured"
    assert FAKE_KEY not in response.text


def test_fingerprint_is_not_reversible_and_never_echoes_the_key() -> None:
    conf = Settings(dashscope_api_key=FAKE_KEY)
    printed = conf.qwen_key_fingerprint()
    assert printed is not None and FAKE_KEY not in printed and len(printed) < len(FAKE_KEY)
    assert Settings(dashscope_api_key="").qwen_key_fingerprint() is None


# ------------------------------------------------------------------ 没有 Mock 分支


def test_production_assembly_has_no_test_transport(settings_factory) -> None:
    """create_app 不传 transport 时，客户端就是真实出站；测试桩只在显式注入时存在。

    用 settings_factory 的临时库，绝不去碰 backend/data/apocnote.db。
    """
    with TestClient(create_app(settings_factory(dashscope_api_key=""))) as client:
        assert client.app.state.ai._transport is None
        # 缺密钥时既不返回笔记，也不留下任何记录
        response = client.post("/api/v1/notes/generate", json=GENERATE_BODY)
        assert response.status_code == 503
        assert "chapters" not in response.json()
        assert client.get("/api/v1/notes").json() == []


def test_source_tree_contains_no_mock_note_fallback() -> None:
    """生产代码里不许出现「调用失败就返回示例笔记」的分支。"""
    banned = ("MOCK_NOTE", "mock_note", "fake_note", "sample_note", "demo_note")
    roots = [BACKEND_DIR / "app"]
    offenders = []
    for root in roots:
        for path in root.rglob("*.py"):
            if "tests" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            offenders.extend(f"{path.name}:{token}" for token in banned if token in text)
    assert not offenders, f"生产代码出现示例数据兜底：{offenders}"


# ------------------------------------------------------------------ live_check


def run_live_check(**env_overrides: str) -> subprocess.CompletedProcess[str]:
    """在干净子进程里跑 scripts/live_check.py，显式钉住提供商与空密钥。

    进程环境优先于 .env，所以即使开发者本机 backend/.env 里有真密钥，
    这些用例也不会打真实接口。
    """
    env = dict(os.environ)
    env.update(
        {
            "AI_PROVIDER": "qwen",
            "DASHSCOPE_API_KEY": "",
            "DEEPSEEK_API_KEY": "",
            **env_overrides,
        }
    )
    return subprocess.run(
        [sys.executable, "scripts/live_check.py"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )


def test_live_check_reports_skipped_without_a_key() -> None:
    """没密钥时脚本必须明确 SKIPPED，而不是悄悄「通过」（Qwen 路径）。"""
    proc = run_live_check()
    assert proc.returncode == 3, f"退出码应为 3（跳过），实际 {proc.returncode}\n{proc.stdout}\n{proc.stderr}"
    assert "REAL_AI_TEST=SKIPPED" in proc.stdout
    assert "PROVIDER=qwen" in proc.stdout
    assert "REASON=DASHSCOPE_API_KEY_NOT_CONFIGURED" in proc.stdout
    assert "REAL_AI_TEST=PASSED" not in proc.stdout
    assert "DASHSCOPE_API_KEY = （未配置）" in proc.stdout, "未配置时必须明说，而不是显示空串冒充有值"
    assert "sk-" not in proc.stdout and "sk-" not in proc.stderr, "脚本输出不允许出现密钥"
    assert "compatible-mode/v1/chat/completions" in proc.stdout, "要能看到真实请求地址，便于核对配置"


def test_live_check_reports_skipped_without_a_deepseek_key() -> None:
    """切到 DeepSeek 后没配密钥，同样必须 SKIPPED，并且指向 DeepSeek 的地址与变量名。"""
    proc = run_live_check(AI_PROVIDER="deepseek")
    assert proc.returncode == 3, f"{proc.stdout}\n{proc.stderr}"
    assert "REAL_AI_TEST=SKIPPED" in proc.stdout
    assert "PROVIDER=deepseek" in proc.stdout
    assert "REASON=DEEPSEEK_API_KEY_NOT_CONFIGURED" in proc.stdout
    assert "DEEPSEEK_API_KEY = （未配置）" in proc.stdout
    assert "https://api.deepseek.com/chat/completions" in proc.stdout
    assert "sk-" not in proc.stdout and "sk-" not in proc.stderr
