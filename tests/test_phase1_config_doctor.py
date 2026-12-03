import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient


def test_missing_required_setting_fails_fast_with_clear_error(monkeypatch):
    from core.config import ConfigError, Settings

    for key in ("GROQ_API_KEY", "GEMINI_API_KEY", "TAVILY_API_KEY", "APP_SECRET_KEY"):
        monkeypatch.delenv(key, raising=False)

    with pytest.raises(ConfigError) as exc_info:
        Settings(_env_file=None, gemini_api_key="g", tavily_api_key="t")

    msg = str(exc_info.value)
    assert "GROQ_API_KEY" in msg
    assert "https://console.groq.com" in msg

    with pytest.raises(ConfigError) as prod_exc:
        Settings(
            _env_file=None,
            groq_api_key="g",
            gemini_api_key="m",
            tavily_api_key="t",
            app_env="production",
            app_secret_key="change-me",
        )
    assert "APP_SECRET_KEY" in str(prod_exc.value)


def test_grouped_settings_and_pricing_estimation():
    from core.config import settings

    for attr in (
        "app",
        "auth",
        "llm",
        "rate_limit",
        "redis",
        "postgres",
        "qdrant",
        "maps",
        "google",
        "search",
        "guardrails",
        "retention",
        "pricing",
        "cors",
    ):
        assert hasattr(settings, attr)

    cost = settings.pricing.estimate_cost_usd(settings.groq_model, 1_000_000, 1_000_000)
    assert cost > 0
    assert settings.llm.max_tool_rounds >= 1
    assert settings.rate_limit.max_requests_per_hour >= 1


def test_get_meta_returns_only_public_data_and_cache_header(monkeypatch):
    from api.main import app
    from core.config import settings

    monkeypatch.setattr(settings, "groq_api_key", "gsk_super_secret_should_never_leak")
    monkeypatch.setattr(settings, "gemini_api_key", "AIza_super_secret_should_never_leak")
    monkeypatch.setattr(settings, "app_secret_key", "super-secret-signing-key-123456")
    monkeypatch.setattr(settings, "user_tokens", json.dumps({"secret-user-tok": "owner-1"}))

    with patch("db.qdrant_client.ensure_collection", new=AsyncMock()):
        with TestClient(app) as client:
            resp = client.get("/meta")

    assert resp.status_code == 200
    assert "max-age=" in resp.headers.get("cache-control", "")
    data = resp.json()
    raw = json.dumps(data)

    assert "gsk_super_secret" not in raw
    assert "AIza_super_secret" not in raw
    assert "super-secret-signing-key" not in raw
    assert "secret-user-tok" not in raw
    assert "database_url" not in data

    assert data["app_name"] == settings.app_name
    assert data["app_version"] == settings.app_version
    assert len(data["agents"]) >= 4
    assert "UTC" in data["timezones"]
    assert "Asia/Kolkata" in data["timezones"]
    assert data["limits"]["rate_limit_max_per_hour"] == settings.rate_limit_max_per_hour
    assert data["features"]["demo_mode"] == settings.demo_mode


def test_doctor_good_and_bad_config_never_prints_secrets(monkeypatch, capsys):
    from core import doctor
    from core.config import Settings

    good = Settings(
        _env_file=None,
        groq_api_key="gsk_secret_token_alpha",
        gemini_api_key="AIza_secret_token_beta",
        tavily_api_key="tvly_secret_token_gamma",
        app_env="development",
        app_secret_key="0123456789abcdef0123456789abcdef",
        cors_origins="http://localhost:8501",
    )

    with (
        patch.object(doctor, "_check_postgres_and_migrations", new=AsyncMock(return_value=("pass", "ok (head)", ""))),
        patch.object(doctor, "check_redis_health", new=AsyncMock(return_value="ok")),
        patch.object(doctor, "check_qdrant_health", new=AsyncMock(return_value="ok")),
    ):
        rc = doctor.run_doctor_sync(settings_obj=good)
    out = capsys.readouterr().out
    assert rc == 0
    assert "gsk_secret_token_alpha" not in out
    assert "0123456789abcdef" not in out

    bad = Settings(
        _env_file=None,
        groq_api_key="gsk_bad",
        gemini_api_key="AIza_bad",
        tavily_api_key="tvly_bad",
        app_env="development",
        app_secret_key="short",
        cors_origins="*",
    )
    with (
        patch.object(doctor, "_check_postgres_and_migrations", new=AsyncMock(return_value=("fail", "db down", "Start PostgreSQL"))),
        patch.object(doctor, "check_redis_health", new=AsyncMock(return_value="error: refused")),
        patch.object(doctor, "check_qdrant_health", new=AsyncMock(return_value="ok")),
    ):
        bad_rc = doctor.run_doctor_sync(settings_obj=bad)
    bad_out = capsys.readouterr().out
    assert bad_rc != 0
    assert "APP_SECRET_KEY" in bad_out
    assert "CORS_ORIGINS" in bad_out
    assert "POSTGRES" in bad_out.upper()


def test_configuration_docs_in_sync_with_settings():
    from scripts.generate_config_docs import check_docs_in_sync

    assert Path("docs/CONFIGURATION.md").exists()
    ok, diff_msg = check_docs_in_sync()
    assert ok, diff_msg


def test_hardcoding_check_flags_violations_and_passes_clean_repo(tmp_path):
    from scripts.check_hardcoding import scan_file, scan_repo

    bad_file = tmp_path / "bad_sample.py"
    bad_file.write_text(
        'MAX_RETRIES_LOCAL = 42\nAPI_ENDPOINT = "https://hardcoded.example.com/v1"\n',
        encoding="utf-8",
    )
    violations = scan_file(bad_file)
    assert len(violations) >= 2

    repo_violations = scan_repo()
    assert repo_violations == [], f"Rule-0 hardcoding violations found: {repo_violations}"
