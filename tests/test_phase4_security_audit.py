import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient


@pytest.mark.asyncio
async def test_idempotency_replay_conflict_and_concurrent_approve(tmp_path, monkeypatch):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from api import main
    from core.config import settings
    from db import postgres, redis_client

    test_db = tmp_path / "phase4_idem.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{test_db.as_posix()}")
    maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(postgres.Base.metadata.create_all)

    orig_engine, orig_maker, orig_main_maker = postgres.engine, postgres.AsyncSessionLocal, main.AsyncSessionLocal
    postgres.engine, postgres.AsyncSessionLocal, main.AsyncSessionLocal = engine, maker, maker

    async def override_get_db():
        async with maker() as db:
            try:
                yield db
                await db.commit()
            except Exception:
                await db.rollback()
                raise

    main.app.dependency_overrides[main.get_db] = override_get_db
    monkeypatch.setattr(settings, "user_tokens", "owner-1:tok-owner,user-2:tok-u2")
    monkeypatch.setattr(settings, "owner_user_id", "owner-1")
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "live_tools_enabled", True)
    monkeypatch.setattr(settings, "allowed_recipient_domains", "example.com")
    redis_client._fallback_rl.clear()

    chat_calls = 0

    async def fake_run_graph(prompt, **kwargs):
        nonlocal chat_calls
        chat_calls += 1
        return {
            "current_agent": "email",
            "step1_agent": "Email Agent",
            "step1_input": prompt,
            "step1_reply": "Draft ready for approval.",
            "step2_agent": None,
            "step2_input": None,
            "step2_reply": None,
            "next_agent": None,
            "agent_output": "Draft ready for approval.",
            "provider": "groq",
            "actions": [{"agent": "email", "action": "propose_send_email", "detail": "Pending", "status": "success"}],
            "errors": [],
            "pending_actions": [
                {
                    "agent": "email",
                    "action_type": "send_email",
                    "payload": {"action": "send", "to": "client@example.com", "subject": "Hello", "body": "Hi"},
                    "preview": "To: client@example.com",
                }
            ],
            "telemetry": [],
        }

    fake_send = MagicMock(return_value="Sent")

    try:
        with (
            patch.object(main, "run_graph", side_effect=fake_run_graph),
            patch.object(main, "store_memory", new=AsyncMock()),
            patch("tools.gmail_tool.send_email", fake_send),
            patch("db.qdrant_client.ensure_collection", new=AsyncMock()),
        ):
            with TestClient(main.app) as client:
                # 1. /chat with Idempotency-Key replays cached reply without re-running graph
                r1 = client.post(
                    "/chat",
                    headers={"Authorization": "Bearer tok-owner", "Idempotency-Key": "chat-key-1", "X-Request-ID": "req-p4-1"},
                    json={"message": "Send mail", "session_id": "s-idem", "agent_mode": "email"},
                )
                assert r1.status_code == 200
                r2 = client.post(
                    "/chat",
                    headers={"Authorization": "Bearer tok-owner", "Idempotency-Key": "chat-key-1"},
                    json={"message": "Send mail", "session_id": "s-idem", "agent_mode": "email"},
                )
                assert r2.status_code == 200
                assert r2.headers.get("Idempotency-Replayed") == "true"
                assert r2.json() == r1.json()
                assert chat_calls == 1

                # Reusing same Idempotency-Key with DIFFERENT payload fails with 409 Conflict
                r_conflict = client.post(
                    "/chat",
                    headers={"Authorization": "Bearer tok-owner", "Idempotency-Key": "chat-key-1"},
                    json={"message": "Different message", "session_id": "s-idem", "agent_mode": "email"},
                )
                assert r_conflict.status_code == 409

                # 2. Concurrent approve with/without same Idempotency-Key executes write ONLY ONCE
                approvals = client.get("/approvals", headers={"Authorization": "Bearer tok-owner"}).json()
                assert len(approvals) == 1
                action_id = approvals[0]["id"]
                assert approvals[0]["request_id"] == "req-p4-1"
                assert approvals[0]["client_ip"]

                import httpx

                transport = httpx.ASGITransport(app=main.app)
                async with httpx.AsyncClient(transport=transport, base_url="http://test") as aclient:
                    res_a, res_b = await asyncio.gather(
                        aclient.post(
                            f"/approvals/{action_id}/approve",
                            headers={"Authorization": "Bearer tok-owner", "Idempotency-Key": "approve-k1"},
                        ),
                        aclient.post(
                            f"/approvals/{action_id}/approve",
                            headers={"Authorization": "Bearer tok-owner", "Idempotency-Key": "approve-k2"},
                        ),
                    )
                codes = sorted([res_a.status_code, res_b.status_code])
                assert codes in ([200, 409], [200, 200])
                assert fake_send.call_count == 1

                # Replay with same Idempotency-Key returns stored 200 result and never re-sends
                replay = client.post(
                    f"/approvals/{action_id}/approve",
                    headers={"Authorization": "Bearer tok-owner", "Idempotency-Key": "approve-k1"},
                )
                assert replay.status_code in (200, 409)
                assert fake_send.call_count == 1
    finally:
        main.app.dependency_overrides.clear()
        postgres.engine, postgres.AsyncSessionLocal, main.AsyncSessionLocal = orig_engine, orig_maker, orig_main_maker
        await engine.dispose()


def test_production_requires_shared_redis_and_supports_tls_config(monkeypatch):
    from core.config import ConfigError, Settings
    from db import redis_client

    with pytest.raises(ConfigError, match="REDIS_URL"):
        Settings(
            groq_api_key="gsk_test_1234",
            gemini_api_key="AIzaTest1234567890",
            tavily_api_key="tvly-test-1234",
            app_env="production",
            app_secret_key="a" * 32,
            database_url="postgresql+asyncpg://prod:pw@db.example.com:5432/app",
            redis_url="redis://localhost:6379/0",
        )

    s = Settings(
        groq_api_key="gsk_test_1234",
        gemini_api_key="AIzaTest1234567890",
        tavily_api_key="tvly-test-1234",
        app_env="production",
        app_secret_key="a" * 32,
        database_url="postgresql+asyncpg://prod:pw@db.example.com:5432/app",
        redis_url="rediss://redis.example.com:6379/0",
        redis_password="super-redis-password",
        redis_ssl_cert_reqs="required",
        qdrant_api_key="qdrant-secret-key",
        postgres_ssl_mode="require",
    )
    kwargs = redis_client._build_redis_client_kwargs(s.redis)
    assert kwargs["password"] == "super-redis-password"
    assert kwargs["ssl_cert_reqs"] == "required"


@pytest.mark.asyncio
async def test_spending_caps_kill_switches_stream_limits_and_turnstile(monkeypatch):
    from api import main
    from core.config import settings
    from db import redis_client

    redis_client._fallback_rl.clear()
    monkeypatch.setattr(settings, "user_tokens", "owner-1:tok-owner,u1:tok-u1")
    monkeypatch.setattr(settings, "owner_user_id", "owner-1")
    monkeypatch.setattr(settings, "daily_user_llm_calls_limit", 1)
    monkeypatch.setattr(settings, "max_concurrent_streams_per_user", 1)
    monkeypatch.setattr(redis_client, "get_redis", AsyncMock(side_effect=ConnectionError("offline")))

    with (
        patch("db.qdrant_client.ensure_collection", new=AsyncMock()),
        patch.object(main, "run_graph", new=AsyncMock(return_value={
            "current_agent": "research", "agent_output": "ok", "provider": "groq",
            "actions": [], "errors": [], "pending_actions": [], "telemetry": [],
        })),
        patch.object(main, "store_memory", new=AsyncMock()),
    ):
        with TestClient(main.app) as client:
            # First request succeeds and uses daily LLM call quota (limit=1)
            ok = client.post(
                "/chat",
                headers={"Authorization": "Bearer tok-u1"},
                json={"message": "Hi", "session_id": "s1"},
            )
            assert ok.status_code == 200

            # Second request hits daily spending cap -> 429, while /health/live stays 200!
            capped = client.post(
                "/chat",
                headers={"Authorization": "Bearer tok-u1"},
                json={"message": "Hi again", "session_id": "s1"},
            )
            assert capped.status_code == 429
            assert "cap" in capped.json()["detail"].lower()
            assert client.get("/health/live").status_code == 200
            meta = client.get("/meta").json()
            assert "maintenance_read_only" in meta["features"]
            assert "live_tools_enabled" in meta["features"]

            # Kill switch: maintenance_read_only blocks writes with 503
            monkeypatch.setattr(settings, "maintenance_read_only", True)
            maint = client.post(
                "/chat",
                headers={"Authorization": "Bearer tok-owner"},
                json={"message": "Hi", "session_id": "s1"},
            )
            assert maint.status_code == 503
            monkeypatch.setattr(settings, "maintenance_read_only", False)

            # Kill switch: live_tools_enabled=False prevents live Google writes
            monkeypatch.setattr(settings, "demo_mode", False)
            monkeypatch.setattr(settings, "live_tools_enabled", True)
            assert main.can_use_real_google_tools_effective(
                main.AuthenticatedUser(user_id="owner-1", is_owner=True, is_demo=False)
            ) is True
            monkeypatch.setattr(settings, "live_tools_enabled", False)
            assert main.can_use_real_google_tools_effective(
                main.AuthenticatedUser(user_id="owner-1", is_owner=True, is_demo=False)
            ) is False

            # Optional Cloudflare Turnstile CAPTCHA check on /auth/demo
            monkeypatch.setattr(settings, "demo_mode", True)
            monkeypatch.setattr(settings, "allow_public_demo", True)
            monkeypatch.setattr(settings, "captcha_enabled", True)
            monkeypatch.setattr(settings, "turnstile_secret_key", "turnstile-secret")
            no_cap = client.post("/auth/demo")
            assert no_cap.status_code == 400
            with patch.object(main, "verify_turnstile_token", new=AsyncMock(return_value=(True, ""))):
                yes_cap = client.post("/auth/demo", headers={"X-Turnstile-Token": "valid-tok"})
                assert yes_cap.status_code == 200

            # /usage/caps endpoint exposes per-user & global quotas
            caps = client.get("/usage/caps", headers={"Authorization": "Bearer tok-u1"})
            assert caps.status_code == 200
            caps_data = caps.json()
            assert caps_data["metrics"]["llm_calls"]["user_used"] >= 1
            assert caps_data["metrics"]["llm_calls"]["user_limit"] == 1


@pytest.mark.asyncio
async def test_stream_idempotency_concurrent_streams_and_recipient_domain_guard(tmp_path, monkeypatch):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from api import main
    from core.config import settings
    from core.security import anonymize_client_ip
    from db import postgres, redis_client

    assert anonymize_client_ip("203.0.113.42") == "203.0.113.0"
    assert anonymize_client_ip("2001:db8:85a3::8a2e:370:7334").startswith("2001:db8:85a3:")

    test_db = tmp_path / "phase4_stream.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{test_db.as_posix()}")
    maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(postgres.Base.metadata.create_all)

    orig_engine, orig_maker, orig_main_maker = postgres.engine, postgres.AsyncSessionLocal, main.AsyncSessionLocal
    postgres.engine, postgres.AsyncSessionLocal, main.AsyncSessionLocal = engine, maker, maker

    async def override_get_db():
        async with maker() as db:
            try:
                yield db
                await db.commit()
            except Exception:
                await db.rollback()
                raise

    main.app.dependency_overrides[main.get_db] = override_get_db
    monkeypatch.setattr(settings, "user_tokens", "owner-1:tok-owner")
    monkeypatch.setattr(settings, "owner_user_id", "owner-1")
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "live_tools_enabled", True)
    monkeypatch.setattr(settings, "allowed_recipient_domains", "trusted.example")
    monkeypatch.setattr(settings, "max_concurrent_streams_per_user", 1)
    redis_client._fallback_rl.clear()

    stream_calls = 0

    async def fake_stream_graph(*args, **kwargs):
        nonlocal stream_calls
        stream_calls += 1
        yield {"type": "token", "step": 1, "token": "Hello "}
        yield {
            "type": "done",
            "provider": "groq",
            "latency_ms": 12,
            "collaborated": False,
            "agent_name": "Email Agent",
            "step1_agent": "Email Agent",
            "step2_agent": None,
            "state": {
                "current_agent": "email",
                "agent_output": "Hello world",
                "step1_agent": "Email Agent",
                "step1_reply": "Hello world",
                "step2_agent": None,
                "step2_reply": None,
                "next_agent": None,
                "provider": "groq",
                "actions": [{"agent": "email", "action": "draft", "detail": "Pending", "status": "success"}],
                "errors": [],
                "pending_actions": [
                    {
                        "agent": "email",
                        "action_type": "send_email",
                        "payload": {"action": "send", "to": "outsider@blocked.com", "subject": "Hi", "body": "Test"},
                        "preview": "To: outsider@blocked.com",
                    }
                ],
                "telemetry": [],
            },
        }

    try:
        with (
            patch.object(main, "stream_graph", side_effect=fake_stream_graph),
            patch.object(main, "store_memory", new=AsyncMock()),
            patch("db.qdrant_client.ensure_collection", new=AsyncMock()),
        ):
            with TestClient(main.app) as client:
                with client.stream(
                    "POST",
                    "/chat/stream",
                    headers={"Authorization": "Bearer tok-owner", "Idempotency-Key": "sse-k1", "X-Request-ID": "req-sse-1"},
                    json={"message": "Email outsider", "session_id": "s-sse", "agent_mode": "email"},
                ) as s1:
                    assert s1.status_code == 200
                    body1 = "".join(s1.iter_text())
                    assert "Hello " in body1

                # Replaying SSE with same Idempotency-Key returns cached SSE without re-running graph
                with client.stream(
                    "POST",
                    "/chat/stream",
                    headers={"Authorization": "Bearer tok-owner", "Idempotency-Key": "sse-k1"},
                    json={"message": "Email outsider", "session_id": "s-sse", "agent_mode": "email"},
                ) as s2:
                    assert s2.status_code == 200
                    assert s2.headers.get("Idempotency-Replayed") == "true"
                    body2 = "".join(s2.iter_text())
                    assert "Hello " in body2
                assert stream_calls == 1

                # Concurrent stream slot exhaustion -> 429
                occupied_slot = await main.acquire_stream_slot("owner-1")
                s_blocked = client.post(
                    "/chat/stream",
                    headers={"Authorization": "Bearer tok-owner"},
                    json={"message": "Another stream", "session_id": "s-sse"},
                )
                assert s_blocked.status_code == 429
                await main.release_stream_slot(occupied_slot)

                # Live email approval outside ALLOWED_RECIPIENT_DOMAINS -> 403 Forbidden
                approvals = client.get("/approvals", headers={"Authorization": "Bearer tok-owner"}).json()
                assert len(approvals) == 1
                blocked_approve = client.post(
                    f"/approvals/{approvals[0]['id']}/approve",
                    headers={"Authorization": "Bearer tok-owner"},
                )
                assert blocked_approve.status_code == 403
                assert "allowed_recipient_domains" in blocked_approve.json()["detail"].lower()

                # Action audit logs carry request_id & anonymized client_ip
                logs = client.get("/logs/actions", headers={"Authorization": "Bearer tok-owner"}).json()
                assert logs and logs[0]["request_id"] == "req-sse-1"
                assert logs[0]["client_ip"] is not None
    finally:
        main.app.dependency_overrides.clear()
        postgres.engine, postgres.AsyncSessionLocal, main.AsyncSessionLocal = orig_engine, orig_maker, orig_main_maker
        await engine.dispose()


@pytest.mark.asyncio
async def test_turnstile_verification_unit_and_endpoint(monkeypatch):
    from api import main
    from core import captcha
    from core.config import settings

    monkeypatch.setattr(settings, "captcha_enabled", False)
    assert await captcha.verify_turnstile_token(None) == (True, "")

    monkeypatch.setattr(settings, "captcha_enabled", True)
    monkeypatch.setattr(settings, "turnstile_secret_key", "ts-secret")
    ok_missing, msg_missing = await captcha.verify_turnstile_token("")
    assert ok_missing is False and "required" in msg_missing.lower()

    fake_resp = MagicMock()
    fake_resp.raise_for_status = MagicMock()
    fake_resp.json.return_value = {"success": True}
    fake_client = MagicMock()
    fake_client.__aenter__ = AsyncMock(return_value=fake_client)
    fake_client.__aexit__ = AsyncMock(return_value=False)
    fake_client.post = AsyncMock(return_value=fake_resp)

    with patch("core.captcha.httpx.AsyncClient", return_value=fake_client):
        assert await captcha.verify_turnstile_token("good-token", remote_ip="203.0.113.5") == (True, "")
        fake_resp.json.return_value = {"success": False, "error-codes": ["timeout-or-duplicate"]}
        ok_bad, msg_bad = await captcha.verify_turnstile_token("stale-token")
        assert ok_bad is False and "timeout-or-duplicate" in msg_bad

    with patch("db.qdrant_client.ensure_collection", new=AsyncMock()):
        with TestClient(main.app) as client:
            with patch.object(main, "verify_turnstile_token", new=AsyncMock(return_value=(True, ""))):
                r = client.post("/auth/captcha/verify", json={"token": "good-token"})
                assert r.status_code == 200 and r.json()["verified"] is True


@pytest.mark.asyncio
async def test_retention_cleanup_preserves_active_users_and_purges_expired(tmp_path, monkeypatch):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from core import retention
    from core.config import settings
    from db import postgres

    db_file = tmp_path / "retention.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(postgres.Base.metadata.create_all)

    monkeypatch.setattr(settings, "log_retention_days", 30)
    monkeypatch.setattr(settings, "conversation_retention_days", 30)
    monkeypatch.setattr(settings, "idempotency_retention_days", 2)

    now = datetime.now(UTC)
    old_ts = now - timedelta(days=45)
    recent_ts = now - timedelta(days=2)

    try:
        async with maker() as db:
            # Active session + recent logs
            db.add(postgres.ChatSession(user_id="active-u", session_id="s-act", title="Active", created_at=recent_ts, updated_at=recent_ts))
            db.add(postgres.ConversationHistory(user_id="active-u", session_id="s-act", agent="research", role="user", content="keep me", created_at=recent_ts))
            db.add(postgres.ActionLog(user_id="active-u", session_id="s-act", agent="research", action="search", detail="recent", status="success", created_at=recent_ts))

            # Stale session + expired logs + expired idempotency key
            db.add(postgres.ChatSession(user_id="old-u", session_id="s-old", title="Old", created_at=old_ts, updated_at=old_ts))
            db.add(postgres.ConversationHistory(user_id="old-u", session_id="s-old", agent="research", role="user", content="purge me", created_at=old_ts))
            db.add(postgres.ActionLog(user_id="old-u", session_id="s-old", agent="research", action="search", detail="old", status="success", created_at=old_ts))
            db.add(postgres.IdempotencyRecord(
                user_id="old-u", endpoint="/chat", idempotency_key="k-exp",
                request_hash="abc", status="completed", status_code=200, response_json="{}",
                created_at=old_ts, expires_at=now - timedelta(hours=1),
            ))
            await db.commit()

        fake_qdrant = MagicMock()
        fake_qdrant.delete = AsyncMock()
        with patch("core.retention.get_qdrant", AsyncMock(return_value=fake_qdrant)):
            stats = await retention.run_retention_cleanup(session_maker=maker)

        assert stats["expired_logs"] >= 1
        assert stats["expired_sessions"] >= 1
        assert stats["expired_messages"] >= 1
        assert stats["expired_idempotency_keys"] >= 1

        async with maker() as db:
            msgs_act, _, tot_act = await postgres.list_session_messages(db, "active-u", "s-act")
            assert tot_act == 1 and msgs_act[0]["content"] == "keep me"
            _, _, tot_old = await postgres.list_session_messages(db, "old-u", "s-old")
            assert tot_old == 0
    finally:
        await engine.dispose()
