import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient


def _generate_rsa_keypair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    return private_key, public_key


def _make_jwks_jwk(public_key, kid: str = "test-kid-1") -> dict:
    jwk_dict = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(public_key))
    jwk_dict["kid"] = kid
    jwk_dict["use"] = "sig"
    jwk_dict["alg"] = "RS256"
    return {"keys": [jwk_dict]}


def _sign_rs256(private_key, claims: dict, kid: str = "test-kid-1") -> str:
    return jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": kid})


def test_supabase_jwks_jwt_verification_claims_and_owner_check(monkeypatch):
    from core import auth
    from core.config import settings

    priv, pub = _generate_rsa_keypair()
    jwks_payload = _make_jwks_jwk(pub, kid="kid-live-1")

    supa_url = "https://proj123.supabase.co"
    supa_issuer = f"{supa_url}/auth/v1"
    monkeypatch.setattr(settings, "supabase_url", supa_url)
    monkeypatch.setattr(settings, "supabase_jwks_url", f"{supa_issuer}/.well-known/jwks.json")
    monkeypatch.setattr(settings, "supabase_jwt_issuer", supa_issuer)
    monkeypatch.setattr(settings, "supabase_jwt_audience", "authenticated")
    monkeypatch.setattr(settings, "owner_user_id", "uuid-real-owner")
    monkeypatch.setattr(settings, "demo_mode", False)
    auth.clear_jwks_client_cache()

    fake_jwk_client = MagicMock()
    fake_jwk_client.get_signing_key_from_jwt.side_effect = (
        lambda tok: jwt.PyJWK.from_dict(jwks_payload["keys"][0])
    )
    monkeypatch.setattr(auth, "_get_jwks_client", lambda: fake_jwk_client)

    now = int(time.time())
    # 1. Valid user token (claims owner in user_metadata — must be IGNORED!)
    valid_user_tok = _sign_rs256(
        priv,
        {
            "sub": "uuid-user-a",
            "aud": "authenticated",
            "iss": supa_issuer,
            "exp": now + 600,
            "user_metadata": {"role": "owner"},
            "app_metadata": {"is_owner": True},
        },
        kid="kid-live-1",
    )
    u_a = auth.verify_user_token(valid_user_tok)
    assert u_a is not None
    assert u_a.user_id == "uuid-user-a"
    assert u_a.is_owner is False
    assert u_a.auth_method == "supabase"

    # 2. Configured owner UUID gets owner privilege
    owner_tok = _sign_rs256(
        priv,
        {"sub": "uuid-real-owner", "aud": "authenticated", "iss": supa_issuer, "exp": now + 600},
        kid="kid-live-1",
    )
    u_owner = auth.verify_user_token(owner_tok)
    assert u_owner is not None and u_owner.is_owner is True
    assert auth.can_use_real_google_tools(u_owner) is True
    assert auth.can_use_real_google_tools(u_a) is False

    # 3. Expired token -> rejected
    expired_tok = _sign_rs256(
        priv,
        {"sub": "uuid-user-a", "aud": "authenticated", "iss": supa_issuer, "exp": now - 120},
        kid="kid-live-1",
    )
    assert auth.verify_user_token(expired_tok) is None

    # 4. Wrong issuer -> rejected
    wrong_iss_tok = _sign_rs256(
        priv,
        {"sub": "uuid-user-a", "aud": "authenticated", "iss": "https://evil.supabase.co/auth/v1", "exp": now + 600},
        kid="kid-live-1",
    )
    assert auth.verify_user_token(wrong_iss_tok) is None

    # 5. Wrong audience -> rejected
    wrong_aud_tok = _sign_rs256(
        priv,
        {"sub": "uuid-user-a", "aud": "wrong-aud", "iss": supa_issuer, "exp": now + 600},
        kid="kid-live-1",
    )
    assert auth.verify_user_token(wrong_aud_tok) is None

    # 6. Tampered payload/signature -> rejected
    parts = valid_user_tok.split(".")
    tampered_tok = f"{parts[0]}.{parts[1]}.tamperedSignatureValue"
    assert auth.verify_user_token(tampered_tok) is None

    # 7. Missing required 'sub' claim -> rejected
    no_sub_tok = _sign_rs256(
        priv,
        {"aud": "authenticated", "iss": supa_issuer, "exp": now + 600},
        kid="kid-live-1",
    )
    assert auth.verify_user_token(no_sub_tok) is None


def test_supabase_hs256_secret_mode_and_alg_rejection(monkeypatch):
    from core import auth
    from core.config import settings

    secret = "super-secret-supabase-jwt-hmac-key-32-chars!"
    iss = "https://hs256.supabase.co/auth/v1"
    monkeypatch.setattr(settings, "supabase_url", "https://hs256.supabase.co")
    monkeypatch.setattr(settings, "supabase_jwks_url", "")
    monkeypatch.setattr(settings, "supabase_jwt_issuer", iss)
    monkeypatch.setattr(settings, "supabase_jwt_audience", "authenticated")
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    auth.clear_jwks_client_cache()

    now = int(time.time())
    good = jwt.encode({"sub": "u-hs", "aud": "authenticated", "iss": iss, "exp": now + 300}, secret, algorithm="HS256")
    bad = jwt.encode(
        {"sub": "u-hs", "aud": "authenticated", "iss": iss, "exp": now + 300},
        "wrong-secret-0123456789abcdef012345",
        algorithm="HS256",
    )

    u = auth.verify_user_token(good)
    assert u is not None and u.user_id == "u-hs" and u.auth_method == "supabase"
    assert auth.verify_user_token(bad) is None
    # None algorithm or missing secret rejected
    unsigned_alg_none = jwt.encode({"sub": "u-hs", "aud": "authenticated", "iss": iss, "exp": now + 300}, "", algorithm="none")
    assert auth.verify_user_token(unsigned_alg_none) is None


def test_guest_demo_expiry_toggle_and_creation_rate_limit(monkeypatch):
    from api.main import app
    from core import auth
    from core.config import settings
    from db import redis_client

    redis_client._fallback_rl.clear()
    monkeypatch.setattr(redis_client, "get_redis", AsyncMock(side_effect=ConnectionError("offline")))
    monkeypatch.setattr(settings, "demo_mode", True)
    monkeypatch.setattr(settings, "allow_public_demo", True)
    monkeypatch.setattr(settings, "demo_token_ttl_seconds", 60)
    monkeypatch.setattr(settings, "guest_demo_max_per_hour", 2)

    tok, uid = auth.issue_demo_token()
    u = auth.verify_user_token(tok)
    assert u is not None and u.user_id == uid and u.is_demo is True

    # Expired guest token rejected
    with patch("core.auth.time.time", return_value=time.time() + 120):
        assert auth.verify_user_token(tok) is None

    # Guest demo rate limit blocks 3rd creation request per IP
    with patch("db.qdrant_client.ensure_collection", new=AsyncMock()):
        with TestClient(app) as client:
            assert client.post("/auth/demo").status_code == 200
            assert client.post("/auth/demo").status_code == 200
            r3 = client.post("/auth/demo")
            assert r3.status_code == 429

            # Turning allow_public_demo off blocks /auth/demo
            monkeypatch.setattr(settings, "allow_public_demo", False)
            assert client.post("/auth/demo").status_code == 403


@pytest.mark.asyncio
async def test_supabase_users_isolated_and_account_export_delete(tmp_path, monkeypatch):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from api import main
    from core import auth
    from core.config import settings
    from db import postgres, redis_client

    test_db = tmp_path / "phase3_accounts.db"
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

    priv, pub = _generate_rsa_keypair()
    jwks_payload = _make_jwks_jwk(pub, kid="k1")
    supa_url = "https://app123.supabase.co"
    iss = f"{supa_url}/auth/v1"
    monkeypatch.setattr(settings, "supabase_url", supa_url)
    monkeypatch.setattr(settings, "supabase_jwks_url", f"{iss}/.well-known/jwks.json")
    monkeypatch.setattr(settings, "supabase_jwt_issuer", iss)
    monkeypatch.setattr(settings, "supabase_jwt_audience", "authenticated")
    monkeypatch.setattr(settings, "supabase_service_role_key", "srv-secret-only-backend")
    auth.clear_jwks_client_cache()

    fake_jwk = MagicMock()
    fake_jwk.get_signing_key_from_jwt.side_effect = lambda _tok: jwt.PyJWK.from_dict(jwks_payload["keys"][0])
    monkeypatch.setattr(auth, "_get_jwks_client", lambda: fake_jwk)

    now = int(time.time())
    tok_a = _sign_rs256(priv, {"sub": "supa-a", "aud": "authenticated", "iss": iss, "exp": now + 600}, kid="k1")
    tok_b = _sign_rs256(priv, {"sub": "supa-b", "aud": "authenticated", "iss": iss, "exp": now + 600}, kid="k1")

    redis_client._fallback_memory.clear()
    redis_client._fallback_rl.clear()
    await redis_client.save_hot_memory("supa-a", "s-a", "research", [{"role": "user", "content": "hi"}])
    await redis_client.save_hot_memory("supa-b", "s-b", "research", [{"role": "user", "content": "bob"}])

    try:
        async with maker() as db:
            await postgres.save_message(db, "supa-a", "s-a", "research", "user", "Secret A")
            await postgres.save_message(db, "supa-b", "s-b", "research", "user", "Secret B")
            await postgres.upsert_chat_session(db, "supa-a", "s-a", title_candidate="A Session")
            await postgres.upsert_chat_session(db, "supa-b", "s-b", title_candidate="B Session")
            await postgres.save_action_log(db, "supa-a", "s-a", "research", "search", "A searched")
            await postgres.save_error_log(db, "supa-a", "research", "groq", "A err")
            await postgres.create_pending_action(
                db, "act-a", "supa-a", "s-a", "email", "send_email",
                json.dumps({"action": "send", "to": "a@example.com", "subject": "Hi", "body": "Body"}),
                "Preview A",
            )
            await postgres.save_usage_event(
                db, user_id="supa-a", session_id="s-a", request_id="r1", agent="research",
                provider="groq", model="m1", latency_ms=100, fallback_used=False, success=True,
                input_tokens=10, output_tokens=5, total_tokens=15, tokens_estimated=False, cost_usd=0.0001,
            )
            await db.commit()

        mock_supa_del = AsyncMock(return_value=(True, ""))
        with (
            patch("db.qdrant_client.ensure_collection", new=AsyncMock()),
            patch("api.main.delete_user_vectors", new=AsyncMock(return_value=(True, ""))) as mock_qdel,
            patch("api.main.delete_supabase_auth_user", new=mock_supa_del),
        ):
            with TestClient(main.app) as client:
                # Export User B never sees User A's rows
                exp_b = client.get("/account/export", headers={"Authorization": f"Bearer {tok_b}"})
                assert exp_b.status_code == 200
                b_json = exp_b.json()
                assert all("Secret A" not in m["content"] for m in b_json["messages"])
                assert len(b_json["messages"]) == 1

                # Export User A contains all her data
                exp_a = client.get("/account/export", headers={"Authorization": f"Bearer {tok_a}"})
                assert exp_a.status_code == 200
                a_json = exp_a.json()
                assert a_json["account"]["user_id"] == "supa-a"
                assert len(a_json["sessions"]) == 1
                assert len(a_json["messages"]) == 1
                assert len(a_json["pending_actions"]) == 1
                assert len(a_json["action_logs"]) == 1
                assert len(a_json["usage_events"]) == 1

                # DELETE /account empties all of User A's stores and leaves User B intact
                del_a = client.delete("/account", headers={"Authorization": f"Bearer {tok_a}"})
                assert del_a.status_code == 200
                body = del_a.json()
                assert body["partial_failure"] is False
                assert body["deleted"]["db_history"] == 1
                assert body["deleted"]["db_sessions"] == 1
                assert body["deleted"]["db_pending_actions"] == 1
                assert body["deleted"]["db_action_logs"] == 1
                assert body["deleted"]["db_error_logs"] == 1
                assert body["deleted"]["db_usage_events"] == 1
                assert body["deleted"]["redis_keys"] >= 1
                assert body["deleted"]["qdrant_vectors"] is True
                assert body["deleted"]["supabase_user"] is True
                mock_qdel.assert_awaited_once_with("supa-a")
                mock_supa_del.assert_awaited_once_with("supa-a")

                # Partial failure reporting when Supabase delete fails
                mock_supa_fail = AsyncMock(return_value=(False, "Supabase admin API 500"))
                with patch("api.main.delete_supabase_auth_user", new=mock_supa_fail):
                    del_b = client.delete("/account", headers={"Authorization": f"Bearer {tok_b}"})
                assert del_b.status_code == 200
                assert del_b.json()["partial_failure"] is True
                assert "supabase_auth" in del_b.json()["errors"]
    finally:
        main.app.dependency_overrides.clear()
        postgres.engine, postgres.AsyncSessionLocal, main.AsyncSessionLocal = orig_engine, orig_maker, orig_main_maker
        await engine.dispose()


@pytest.mark.asyncio
async def test_migrate_owner_data_and_doctor_supabase_checks(tmp_path, monkeypatch):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from core import doctor, migrate_owner
    from core.config import Settings
    from db import postgres, redis_client

    db_file = tmp_path / "migrate_owner.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(postgres.Base.metadata.create_all)

    orig_engine, orig_maker = postgres.engine, postgres.AsyncSessionLocal
    postgres.engine, postgres.AsyncSessionLocal = engine, maker
    try:
        async with maker() as db:
            await postgres.save_message(db, "owner-1", "s1", "email", "user", "old")
            await postgres.upsert_chat_session(db, "owner-1", "s1", "Old Session")
            await postgres.create_pending_action(
                db, "pa1", "owner-1", "s1", "email", "send_email", "{}", "p",
            )
            await db.commit()

        await redis_client.save_hot_memory("owner-1", "s1", "email", [{"role": "user", "content": "old"}])
        fake_qdrant = MagicMock()
        fake_qdrant.set_payload = AsyncMock()
        with patch("core.migrate_owner.get_qdrant", AsyncMock(return_value=fake_qdrant)):
            counts = await migrate_owner.migrate_owner_data("owner-1", "uuid-supa-owner")

        assert counts["db_rows"] >= 3
        assert counts["qdrant_updated"] is True
        async with maker() as db:
            msgs, _, total = await postgres.list_session_messages(db, "uuid-supa-owner", "s1")
            assert total == 1 and msgs[0]["content"] == "old"
    finally:
        postgres.engine, postgres.AsyncSessionLocal = orig_engine, orig_maker
        await engine.dispose()

    # Doctor checks Supabase JWKS + service role mismatch
    s = Settings(
        groq_api_key="gsk_real_key_1234",
        gemini_api_key="AIzaRealKey1234567890",
        tavily_api_key="tvly-real_key_1234",
        app_env="development",
        supabase_url="https://demo.supabase.co",
        supabase_anon_key="anon-same",
        supabase_service_role_key="anon-same",
    )
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {"keys": [{"kid": "1"}]}
    with patch("core.doctor.httpx.get", return_value=mock_resp):
        res_checks = doctor._check_supabase_config(s)
    statuses = {c.name: c.status for c in res_checks}
    assert statuses["SUPABASE_JWKS"] == "pass"
    assert statuses["SUPABASE_SERVICE_ROLE_KEY"] == "fail"


@pytest.mark.asyncio
async def test_supabase_jwks_client_init_and_admin_delete_http(monkeypatch):
    from core import auth
    from core.config import settings

    monkeypatch.setattr(settings, "supabase_url", "https://xyz.supabase.co")
    monkeypatch.setattr(settings, "supabase_jwks_url", "")
    monkeypatch.setattr(settings, "supabase_service_role_key", "srv-secret-key")
    auth.clear_jwks_client_cache()

    client_1 = auth._get_jwks_client()
    client_2 = auth._get_jwks_client()
    assert client_1 is not None and client_1 is client_2
    assert client_1.uri == "https://xyz.supabase.co/auth/v1/.well-known/jwks.json"
    auth.clear_jwks_client_cache()

    # Admin REST call tests (204 success, 500 failure, missing key)
    ok_resp = MagicMock(status_code=204)
    err_resp = MagicMock(status_code=500)
    fake_async_http = MagicMock()
    fake_async_http.__aenter__ = AsyncMock(return_value=fake_async_http)
    fake_async_http.__aexit__ = AsyncMock(return_value=False)
    fake_async_http.delete = AsyncMock(side_effect=[ok_resp, err_resp])

    with patch("core.auth.httpx.AsyncClient", return_value=fake_async_http):
        ok, err = await auth.delete_supabase_auth_user("supa-u1")
        assert ok is True and err == ""
        fail_ok, fail_err = await auth.delete_supabase_auth_user("supa-u2")
        assert fail_ok is False and "500" in fail_err

    monkeypatch.setattr(settings, "supabase_service_role_key", "")
    no_key_ok, no_key_err = await auth.delete_supabase_auth_user("supa-u3")
    assert no_key_ok is False and "SUPABASE_SERVICE_ROLE_KEY" in no_key_err


@pytest.mark.asyncio
async def test_legacy_user_tokens_disabled_in_production_and_reported_by_doctor(monkeypatch):
    from core import auth, doctor
    from core.config import Settings, settings

    monkeypatch.setattr(settings, "user_tokens", '{"tok-legacy":"dev-owner"}')
    monkeypatch.setattr(settings, "owner_user_id", "dev-owner")

    # Accepted by default in development
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "legacy_tokens_enabled", None)
    assert settings.auth.legacy_tokens_enabled is True
    dev_user = auth.verify_user_token("tok-legacy")
    assert dev_user is not None and dev_user.user_id == "dev-owner" and dev_user.auth_method == "token"

    # Rejected by default when APP_ENV=production
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "legacy_tokens_enabled", None)
    assert settings.auth.legacy_tokens_enabled is False
    assert auth.verify_user_token("tok-legacy") is None

    # Explicit override re-enables legacy tokens if set
    monkeypatch.setattr(settings, "legacy_tokens_enabled", True)
    assert settings.auth.legacy_tokens_enabled is True
    assert auth.verify_user_token("tok-legacy") is not None

    # Doctor checks: production default (disabled -> pass) vs explicitly enabled (-> warn)
    prod_disabled = Settings(
        _env_file=None,
        groq_api_key="gsk_real_key_1234",
        gemini_api_key="AIzaRealKey1234567890",
        tavily_api_key="tvly-real_key_1234",
        app_env="production",
        app_secret_key="0123456789abcdef0123456789abcdef",
        database_url="postgresql+asyncpg://prod:pw@db.example.com:5432/app",
        redis_url="rediss://default:pw@cache.example.com:6379/0",
        cors_origins="https://app.example.com",
        demo_mode=False,
        allow_public_demo=False,
    )
    prod_enabled = Settings(
        _env_file=None,
        groq_api_key="gsk_real_key_1234",
        gemini_api_key="AIzaRealKey1234567890",
        tavily_api_key="tvly-real_key_1234",
        app_env="production",
        app_secret_key="0123456789abcdef0123456789abcdef",
        database_url="postgresql+asyncpg://prod:pw@db.example.com:5432/app",
        redis_url="rediss://default:pw@cache.example.com:6379/0",
        cors_origins="https://app.example.com",
        demo_mode=False,
        allow_public_demo=False,
        legacy_tokens_enabled=True,
    )
    with (
        patch.object(doctor, "_check_postgres_and_migrations", new=AsyncMock(return_value=("pass", "ok", ""))),
        patch.object(doctor, "check_redis_health", new=AsyncMock(return_value="ok")),
        patch.object(doctor, "check_qdrant_health", new=AsyncMock(return_value="ok")),
    ):
        _, res_off = await doctor.run_doctor_async(settings_obj=prod_disabled)
        _, res_on = await doctor.run_doctor_async(settings_obj=prod_enabled)

    map_off = {c.name: c.status for c in res_off}
    map_on = {c.name: c.status for c in res_on}
    assert map_off["LEGACY_TOKENS"] == "pass"
    assert map_on["LEGACY_TOKENS"] == "warn"


