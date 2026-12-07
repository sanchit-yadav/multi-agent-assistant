import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest


def test_sentry_before_send_scrubs_secrets_and_pii():
    from core.observability import scrub_sentry_event

    raw_event = {
        "message": "Failed for user alice@example.com phone +15551234567 key gsk_supersecretkey12345",
        "user": {"id": "u-1", "email": "alice@example.com", "ip_address": "203.0.113.55"},
        "request": {
            "headers": {
                "Authorization": "Bearer secret-jwt",
                "Cookie": "session=abc",
                "X-Request-ID": "req-99",
            },
            "data": {"password": "hunter2", "note": "contact bob@example.com"},
        },
        "exception": {"values": [{"value": "Token failure for carol@example.com"}]},
    }

    cleaned = scrub_sentry_event(raw_event)
    assert cleaned["request"]["headers"]["Authorization"] == "[Filtered]"
    assert cleaned["request"]["headers"]["Cookie"] == "[Filtered]"
    assert cleaned["request"]["headers"]["X-Request-ID"] == "req-99"
    assert cleaned["request"]["data"]["password"] == "[Filtered]"
    assert "bob@example.com" not in cleaned["request"]["data"]["note"]
    assert "email" not in cleaned["user"]
    assert "ip_address" not in cleaned["user"]
    assert "alice@example.com" not in cleaned["message"]
    assert "carol@example.com" not in cleaned["exception"]["values"][0]["value"]


def test_setup_error_tracking_respects_config_flag(monkeypatch):
    from core import observability
    from core.config import settings

    monkeypatch.setattr(settings, "sentry_dsn", "")
    assert observability.setup_error_tracking() is False

    fake_init = MagicMock()
    fake_mod = SimpleNamespace(init=fake_init)
    monkeypatch.setitem(sys.modules, "sentry_sdk", fake_mod)
    monkeypatch.setattr(settings, "sentry_dsn", "https://public@example.ingest.sentry.io/1")
    monkeypatch.setattr(settings, "sentry_send_default_pii", False)

    assert observability.setup_error_tracking() is True
    fake_init.assert_called_once()
    kwargs = fake_init.call_args.kwargs
    assert kwargs["send_default_pii"] is False
    assert kwargs["before_send"] is observability.scrub_sentry_event


@pytest.mark.asyncio
async def test_local_backup_and_restore_database_and_qdrant(tmp_path):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from db import postgres
    from scripts.backup_restore import (
        backup_database,
        backup_qdrant_vectors,
        restore_database,
        restore_qdrant_vectors,
    )

    src_db = tmp_path / "src.db"
    dst_db = tmp_path / "dst.db"
    src_url = f"sqlite+aiosqlite:///{src_db.as_posix()}"
    dst_url = f"sqlite+aiosqlite:///{dst_db.as_posix()}"

    src_engine = create_async_engine(src_url)
    maker = async_sessionmaker(bind=src_engine, class_=AsyncSession, expire_on_commit=False)
    now = datetime.now(UTC)
    async with src_engine.begin() as conn:
        await conn.run_sync(postgres.Base.metadata.create_all)

    async with maker() as db:
        db.add(postgres.ChatSession(user_id="u-backup", session_id="s-1", title="Backup Thread", created_at=now, updated_at=now))
        db.add(postgres.ConversationHistory(user_id="u-backup", session_id="s-1", agent="research", role="user", content="hello backup", created_at=now))
        db.add(postgres.ActionLog(user_id="u-backup", session_id="s-1", agent="research", action="search", detail="ok", status="success", request_id="req-b1", client_ip="192.0.2.0", created_at=now))
        await db.commit()
    await src_engine.dispose()

    backup_json = tmp_path / "db_backup.json"
    counts = await backup_database(backup_json, database_url=src_url)
    assert counts["chat_sessions"] == 1
    assert counts["conversation_histories"] == 1
    assert counts["action_logs"] == 1

    restored = await restore_database(backup_json, database_url=dst_url)
    assert restored["chat_sessions"] == 1
    assert restored["conversation_histories"] == 1
    assert restored["action_logs"] == 1

    # Verify restored rows exist identically in destination DB
    dst_engine = create_async_engine(dst_url)
    dst_maker = async_sessionmaker(bind=dst_engine, class_=AsyncSession, expire_on_commit=False)
    async with dst_maker() as db:
        msgs, title, total = await postgres.list_session_messages(db, "u-backup", "s-1")
        assert total == 1 and title == "Backup Thread" and msgs[0]["content"] == "hello backup"
    await dst_engine.dispose()

    # Verify Qdrant vector backup and restore roundtrip
    fake_pt = SimpleNamespace(id="pt-1", vector=[0.1, 0.2, 0.3], payload={"user_id": "u-backup", "text": "hello"})
    fake_qdrant = MagicMock()
    fake_qdrant.scroll = AsyncMock(return_value=([fake_pt], None))
    fake_qdrant.upsert = AsyncMock()

    vec_json = tmp_path / "qdrant_backup.json"
    n_backed = await backup_qdrant_vectors(vec_json, client=fake_qdrant)
    assert n_backed == 1
    n_restored = await restore_qdrant_vectors(vec_json, client=fake_qdrant)
    assert n_restored == 1
    fake_qdrant.upsert.assert_awaited_once()
    upserted_pts = fake_qdrant.upsert.call_args.kwargs["points"]
    assert upserted_pts[0].payload["user_id"] == "u-backup"


def test_deployment_runbook_and_provider_files_present():
    deploy_doc = Path("docs/DEPLOYMENT.md").read_text(encoding="utf-8")
    for host in ("Vercel", "Render", "Supabase", "Upstash", "Qdrant Cloud"):
        assert host in deploy_doc
    assert "scripts.start_server" in Path("render.yaml").read_text(encoding="utf-8")
    assert Path("frontend/vercel.json").exists()

    deploy_wf = Path(".github/workflows/deploy.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch" in deploy_wf
    assert "environment: production" in deploy_wf
    assert "alembic upgrade head" in deploy_wf

    runbook = Path("docs/RUNBOOK.md").read_text(encoding="utf-8")
    for scenario in ("Quota Exhaustion", "Retired", "Redis Outage", "Qdrant Outage", "Abuse", "Leaked Secret"):
        assert scenario in runbook


def test_start_server_runs_migrations_and_execs_uvicorn(monkeypatch):
    from unittest.mock import patch

    from scripts import start_server

    monkeypatch.setenv("PORT", "10000")
    with (
        patch("scripts.start_server.subprocess.run") as mock_run,
        patch("scripts.start_server.os.execvp") as mock_exec,
    ):
        start_server.main()

    mock_run.assert_called_once_with([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    mock_exec.assert_called_once_with(
        "uvicorn",
        ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "10000"],
    )
