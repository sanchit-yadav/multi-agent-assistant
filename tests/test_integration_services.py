import asyncio
import os
import uuid

import pytest

RUN_INTEGRATION = os.getenv("INTEGRATION_TESTS") == "1"


@pytest.mark.skipif(not RUN_INTEGRATION, reason="Set INTEGRATION_TESTS=1 with real Postgres/Redis/Qdrant services")
@pytest.mark.asyncio
async def test_postgres_alembic_and_approval_roundtrip_integration():
    from alembic.config import Config
    from sqlalchemy import text

    from alembic import command
    from core.config import settings
    from db import postgres

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", settings.database_url)
    await asyncio.to_thread(command.upgrade, cfg, "head")

    async with postgres.AsyncSessionLocal() as db:
        res = await db.execute(text("SELECT 1"))
        assert res.scalar() == 1

        uid = f"int-user-{uuid.uuid4().hex[:8]}"
        aid = f"int-act-{uuid.uuid4().hex[:8]}"
        await postgres.create_pending_action(
            db,
            action_id=aid,
            user_id=uid,
            session_id="int-sess",
            agent="email",
            action_type="send_email",
            payload_json='{"action":"send","to":"a@b.com","subject":"S","body":"B"}',
            preview="preview",
        )
        await db.commit()

        claimed, err = await postgres.claim_pending_action_for_execution(db, aid, uid)
        assert err == ""
        assert claimed is not None

        again, err2 = await postgres.claim_pending_action_for_execution(db, aid, uid)
        assert again is None
        assert err2 == "conflict"


@pytest.mark.skipif(not RUN_INTEGRATION, reason="Set INTEGRATION_TESTS=1 with real Postgres/Redis/Qdrant services")
@pytest.mark.asyncio
async def test_redis_real_service_roundtrip_integration():
    from db import redis_client

    redis_client._redis = None
    redis_client._redis_retry_after = 0.0

    health = await redis_client.check_redis_health()
    assert health == "ok"

    uid = f"int-redis-{uuid.uuid4().hex[:8]}"
    await redis_client.save_hot_memory(uid, "s1", "research", [{"role": "user", "content": "hello"}])
    loaded = await redis_client.load_hot_memory(uid, "s1", "research")
    assert loaded == [{"role": "user", "content": "hello"}]

    deleted = await redis_client.clear_hot_memory(uid, "s1")
    assert deleted >= 1
    assert await redis_client.load_hot_memory(uid, "s1", "research") == []

    bucket = f"int-rl-{uuid.uuid4().hex[:8]}"
    assert await redis_client.increment_rate_limit(bucket, window=60) == 1
    assert await redis_client.get_rate_limit_count(bucket) == 1
    await redis_client.close_redis()


@pytest.mark.skipif(not RUN_INTEGRATION, reason="Set INTEGRATION_TESTS=1 with real Postgres/Redis/Qdrant services")
@pytest.mark.asyncio
async def test_qdrant_real_service_roundtrip_integration(monkeypatch):
    from unittest.mock import patch

    from core.config import settings
    from db import qdrant_client

    qdrant_client.reset_qdrant_clients()
    monkeypatch.setattr(settings, "qdrant_collection", f"test_int_{uuid.uuid4().hex[:8]}")
    monkeypatch.setattr(settings, "qdrant_vector_size", 4)
    monkeypatch.setattr(settings, "qdrant_score_threshold", 0.70)

    assert await qdrant_client.check_qdrant_health() == "ok"
    await qdrant_client.ensure_collection()

    with patch.object(qdrant_client, "_embed_text", return_value=[1.0, 0.0, 0.0, 0.0]):
        await qdrant_client.store_memory("alice-int", "research", "s1", "Alice secret fact")
        alice_hits = await qdrant_client.search_memory("alice-int", "research", "secret")
        bob_hits = await qdrant_client.search_memory("bob-int", "research", "secret")

    assert alice_hits == ["Alice secret fact"]
    assert bob_hits == []

    ok, err = await qdrant_client.delete_user_vectors("alice-int", session_id="s1")
    assert ok is True
    assert err == ""

    client = await qdrant_client.get_qdrant()
    await client.delete_collection(settings.qdrant_collection)
    await qdrant_client.close_qdrant()
