import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient


def _auth(monkeypatch, user_id: str = "p4-user") -> dict[str, str]:
    from core.config import settings

    monkeypatch.setattr(settings, "user_tokens", json.dumps({"tok-p4": user_id}))
    return {"Authorization": "Bearer tok-p4"}


def test_observability_uses_langfuse_v4_and_redacts_pii(monkeypatch):
    from core import observability
    from core.config import settings

    observability.reset_langfuse_client()
    monkeypatch.setattr(settings, "langfuse_public_key", "pk-test")
    monkeypatch.setattr(settings, "langfuse_secret_key", "sk-test")
    monkeypatch.setattr(settings, "langfuse_host", "http://localhost:3000")

    mock_obs = MagicMock()
    mock_obs.__enter__ = MagicMock(return_value=mock_obs)
    mock_obs.__exit__ = MagicMock(return_value=False)

    mock_client = MagicMock()
    mock_client.start_as_current_observation.return_value = mock_obs

    with (
        patch("langfuse.Langfuse", return_value=mock_client) as mock_cls,
        patch("langfuse.propagate_attributes", return_value=mock_obs) as mock_prop,
    ):
        assert observability.get_langfuse() is mock_client
        assert observability.get_langfuse() is mock_client
        mock_cls.assert_called_once()

        with observability.trace_request("chat", "user-1", "sess-1", "Email secret@example.com about +15551234567"):
            pass

        mock_client.start_as_current_observation.assert_called_once()
        kwargs = mock_client.start_as_current_observation.call_args.kwargs
        assert "secret@example.com" not in kwargs["input"]
        assert "5551234567" not in kwargs["input"]
        mock_client.trace.assert_not_called()
        mock_prop.assert_called_once()

        observability.shutdown_observability()
        mock_client.flush.assert_called_once()
        mock_client.shutdown.assert_called_once()

    observability.reset_langfuse_client()


def test_langfuse_nested_agent_and_generation_telemetry_redacts_pii(monkeypatch):
    from core import observability
    from core.config import settings
    from core.request_context import reset_request_context, set_request_context

    observability.reset_langfuse_client()
    monkeypatch.setattr(settings, "langfuse_public_key", "pk-test")
    monkeypatch.setattr(settings, "langfuse_secret_key", "sk-test")
    monkeypatch.setattr(settings, "langfuse_host", "https://cloud.langfuse.com")

    obs_calls = []

    class _ObsCM:
        def __init__(self, kwargs):
            self.kwargs = kwargs
            self.updates = []
            obs_calls.append(self)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def update(self, **kwargs):
            self.updates.append(kwargs)

    prop_calls = []

    class _PropCM:
        def __init__(self, kwargs):
            prop_calls.append(kwargs)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    mock_client = MagicMock()
    mock_client.start_as_current_observation.side_effect = lambda **kw: _ObsCM(kw)
    mock_client.auth_check.return_value = True

    async def _run():
        ctx_tokens = set_request_context(request_id="req-lf-42", user_id="u-lf")
        try:
            with (
                patch("langfuse.Langfuse", return_value=mock_client),
                patch("langfuse.propagate_attributes", side_effect=lambda **kw: _PropCM(kw)),
            ):
                assert observability.check_langfuse_status() == "ok"

                with observability.trace_request("api.chat", "u-lf", "s-lf", "Email bob@example.com") as root:
                    async with observability.trace_agent_span("Email Agent", "Draft mail for bob@example.com") as ag_span:
                        observability.trace_llm_generation(
                            "agent.email.generation",
                            {
                                "model": settings.gemini_model,
                                "provider": "gemini",
                                "fallback_used": True,
                                "tokens_estimated": False,
                                "latency_ms": 120,
                                "input_tokens": 50,
                                "output_tokens": 25,
                                "total_tokens": 75,
                                "cost_usd": 0.00012,
                            },
                            input_text="Contact alice@example.com",
                            output_text="Sent preview to +15559876543",
                        )
                        observability.update_trace_span(ag_span, output="Done for alice@example.com")
                    observability.update_trace_span(root, output="Final reply to bob@example.com")
        finally:
            reset_request_context(ctx_tokens)

    asyncio.run(_run())
    assert prop_calls[0]["metadata"]["request_id"] == "req-lf-42"
    assert obs_calls[0].kwargs["as_type"] == "span"
    assert obs_calls[1].kwargs["as_type"] == "agent"
    gen = obs_calls[2].kwargs
    assert gen["as_type"] == "generation"
    assert gen["model"] == settings.gemini_model
    assert gen["usage_details"] == {"input": 50, "output": 25, "total": 75}
    assert gen["cost_details"] == {"total": 0.00012}
    assert gen["metadata"]["provider"] == "gemini"
    assert gen["metadata"]["fallback_used"] is True
    assert gen["metadata"]["request_id"] == "req-lf-42"
    assert "alice@example.com" not in gen["input"]
    assert "5559876543" not in gen["output"]
    observability.reset_langfuse_client()


def test_chat_and_stream_invoke_observability_tracing(monkeypatch):
    from api.main import app

    headers = _auth(monkeypatch)
    trace_calls = []

    class _FakeCM:
        def __init__(self, name):
            self.name = name

        def __enter__(self):
            trace_calls.append(self.name)
            return self

        def __exit__(self, *args):
            return False

    fake_state = {
        "current_agent": "research",
        "agent_output": "Traced reply.",
        "step1_agent": "Research Agent",
        "step1_reply": "Traced reply.",
        "step2_agent": None,
        "step2_reply": None,
        "next_agent": None,
        "provider": "groq",
        "actions": [],
        "errors": [],
        "pending_actions": [],
    }

    async def fake_stream_graph(*args, **kwargs):
        yield {"type": "token", "step": 1, "token": "Traced"}
        yield {
            "type": "done",
            "provider": "groq",
            "latency_ms": 10,
            "collaborated": False,
            "agent_name": "Research Agent",
            "step1_agent": "Research Agent",
            "step2_agent": None,
            "state": fake_state,
        }

    with (
        patch("db.qdrant_client.ensure_collection", new=AsyncMock()),
        patch("api.main.get_rate_limit_count", new=AsyncMock(return_value=0)),
        patch("api.main.increment_rate_limit", new=AsyncMock(return_value=1)),
        patch("api.main._schedule_semantic_memory"),
        patch("api.main.trace_request", side_effect=lambda name, *a, **kw: _FakeCM(name)),
        patch("api.main.run_graph", new=AsyncMock(return_value=fake_state)),
        patch("api.main.stream_graph", side_effect=fake_stream_graph),
    ):
        with TestClient(app) as client:
            r1 = client.post("/chat", json={"message": "Hello", "session_id": "tr-1"}, headers=headers)
            assert r1.status_code == 200
            with client.stream("POST", "/chat/stream", json={"message": "Hello", "session_id": "tr-2"}, headers=headers) as r2:
                assert r2.status_code == 200
                list(r2.iter_lines())

    assert "api.chat" in trace_calls
    assert "api.chat_stream" in trace_calls


def test_health_liveness_readiness_and_degraded_status():
    from api.main import app

    with patch("db.qdrant_client.ensure_collection", new=AsyncMock()):
        with TestClient(app) as client:
            live = client.get("/health/live")
            assert live.status_code == 200
            assert live.json()["status"] == "ok"

            with (
                patch("api.main.check_redis_health", new=AsyncMock(return_value="error: connection refused")),
                patch("api.main.check_qdrant_health", new=AsyncMock(return_value="ok")),
            ):
                degraded = client.get("/health")
                assert degraded.status_code == 200
                assert degraded.json()["status"] == "degraded"

                ready_deg = client.get("/health/ready")
                assert ready_deg.status_code == 200
                assert ready_deg.json()["status"] == "degraded"

            with (
                patch("api.main.check_postgres_health", new=AsyncMock(return_value="error: db down")),
                patch("api.main.check_redis_health", new=AsyncMock(return_value="ok")),
                patch("api.main.check_qdrant_health", new=AsyncMock(return_value="ok")),
            ):
                down = client.get("/health/ready")
                assert down.status_code == 503
                assert down.json()["status"] == "error"


def test_background_memory_task_logs_failure_and_does_not_lose_errors():
    from api.main import _schedule_semantic_memory
    from core.logger import logger

    records: list[str] = []
    sink_id = logger.add(lambda msg: records.append(str(msg)))

    async def _run():
        with patch("api.main.store_memory", new=AsyncMock(side_effect=RuntimeError("qdrant exploded"))):
            task = _schedule_semantic_memory("u1", "s1", "research", "hi", "hello")
            await asyncio.sleep(0.05)
            assert task.done()

    try:
        asyncio.run(_run())
    finally:
        logger.remove(sink_id)
    assert any("qdrant exploded" in r for r in records)


def test_alembic_upgrade_head_creates_all_tables(tmp_path):
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect

    from alembic import command

    db_file = tmp_path / "alembic_verify.db"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_file.as_posix()}")

    command.upgrade(cfg, "head")

    sync_engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    tables = set(inspect(sync_engine).get_table_names())
    sync_engine.dispose()
    assert {
        "conversation_histories",
        "action_logs",
        "error_logs",
        "pending_actions",
        "chat_sessions",
        "usage_events",
        "idempotency_keys",
        "alembic_version",
    } <= tables
    command.check(cfg)


def test_alembic_upgrade_head_handles_pre_alembic_create_all_schema(tmp_path):
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect, text

    from alembic import command
    from db.postgres import Base

    db_file = tmp_path / "pre_alembic_full.db"
    sync_engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_file.as_posix()}")

    command.upgrade(cfg, "head")

    verify_engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    with verify_engine.connect() as conn:
        assert "alembic_version" in set(inspect(conn).get_table_names())
        version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert version == "0003_audit_and_idempotency"
    verify_engine.dispose()
    command.check(cfg)


def test_alembic_upgrade_head_handles_partial_v1_schema_without_version_table(tmp_path):
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    from alembic import command

    db_file = tmp_path / "pre_alembic_v1.db"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_file.as_posix()}")

    command.upgrade(cfg, "0001_initial_schema")
    sync_engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    with sync_engine.begin() as conn:
        conn.execute(text("DROP TABLE alembic_version"))
    sync_engine.dispose()

    command.upgrade(cfg, "head")

    verify_engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    with verify_engine.connect() as conn:
        version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert version == "0003_audit_and_idempotency"
    verify_engine.dispose()
    command.check(cfg)


def test_logs_and_approvals_pagination_offset(monkeypatch):
    from api.main import app
    from db.postgres import ActionLog, AsyncSessionLocal, ErrorLog

    headers = _auth(monkeypatch, user_id="page-user")

    with patch("db.qdrant_client.ensure_collection", new=AsyncMock()):
        with TestClient(app) as client:
            async def _seed():
                async with AsyncSessionLocal() as db:
                    for i in range(5):
                        db.add(
                            ActionLog(
                                user_id="page-user",
                                session_id="s-pg",
                                agent="research",
                                action=f"act-{i}",
                                detail=f"item-{i}",
                                status="success",
                            )
                        )
                        db.add(
                            ErrorLog(
                                user_id="page-user",
                                agent="research",
                                provider="groq",
                                error=f"err-{i}",
                                fallback="gemini",
                                resolved=True,
                            )
                        )
                    await db.commit()

            asyncio.run(_seed())

            page1 = client.get("/logs/actions", params={"limit": 2, "offset": 0}, headers=headers).json()
            page2 = client.get("/logs/actions", params={"limit": 2, "offset": 2}, headers=headers).json()
            assert len(page1) == 2
            assert len(page2) == 2
            assert {a["detail"] for a in page1}.isdisjoint({a["detail"] for a in page2})

            err_p1 = client.get("/logs/errors", params={"limit": 2, "offset": 0}, headers=headers).json()
            err_p2 = client.get("/logs/errors", params={"limit": 2, "offset": 2}, headers=headers).json()
            assert len(err_p1) == 2
            assert len(err_p2) == 2
            assert {e["error"] for e in err_p1}.isdisjoint({e["error"] for e in err_p2})


def test_redis_fallback_cache_evicts_expired_and_enforces_max_keys():
    from db import redis_client

    store = {"expired": (10.0, "a"), "soon": (50.0, "b"), "later": (90.0, "c")}
    redis_client._evict_expired(store, now=20.0)
    assert "expired" not in store

    big = {f"k{i}": (1000.0 + i, i) for i in range(redis_client.MAX_FALLBACK_KEYS + 25)}
    redis_client._evict_expired(big, now=100.0)
    assert len(big) == redis_client.MAX_FALLBACK_KEYS
    assert "k0" not in big


def test_qdrant_and_agent_client_reuse_and_cleanup(monkeypatch):
    from agents.base_agent import BaseAgent, clear_shared_llm_clients
    from core.config import settings
    from db import qdrant_client

    qdrant_client.reset_qdrant_clients()
    clear_shared_llm_clients()
    monkeypatch.setattr(settings, "qdrant_url", "http://localhost:6333")

    a1 = BaseAgent()
    a2 = BaseAgent()
    assert a1._groq is a2._groq
    assert a1._gemini is a2._gemini

    async def _check():
        c1 = await qdrant_client.get_qdrant()
        c2 = await qdrant_client.get_qdrant()
        assert c1 is c2
        await qdrant_client.close_qdrant()
        c3 = await qdrant_client.get_qdrant()
        assert c3 is not c1
        await qdrant_client.close_qdrant()

    asyncio.run(_check())
    clear_shared_llm_clients()


def test_runtime_security_validation_rejects_default_secrets_in_production():
    from core.config import Settings

    with pytest.raises(RuntimeError, match="APP_SECRET_KEY"):
        Settings(
            groq_api_key="g",
            gemini_api_key="m",
            tavily_api_key="t",
            app_env="production",
            app_secret_key="change-me",
        )

    dev = Settings(
        groq_api_key="g",
        gemini_api_key="m",
        tavily_api_key="t",
        app_env="development",
        app_secret_key="change-me",
    )
    dev.validate_runtime_security()


def test_dockerfile_compose_and_devcontainer_hardened():
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")
    assert "uv.lock" in dockerfile
    assert "USER " in dockerfile

    compose = Path("docker-compose.yml").read_text(encoding="utf-8")
    assert "langfuse:3" in compose or "langfuse/langfuse:3" in compose
    assert "langfuse_postgres" in compose
    assert "127.0.0.1:" in compose
    assert ":latest" not in compose

    devc = Path(".devcontainer/devcontainer.json").read_text(encoding="utf-8")
    assert "3.13" in devc
    assert "enableCORS false" not in devc
    assert "enableXsrfProtection false" not in devc
