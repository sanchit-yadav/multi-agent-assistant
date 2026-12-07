import argparse
import asyncio
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from core.config import ConfigError, Settings, get_field_fix_url, get_settings
from core.observability import check_models_live
from db.postgres import check_postgres_health
from db.qdrant_client import check_qdrant_health
from db.redis_client import check_redis_health

_PLACEHOLDER_PREFIXES = ("your_", "replace-with-", "change-me", "dummy-")


@dataclass
class CheckResult:
    name: str
    status: str  # "pass" | "warn" | "fail"
    detail: str
    fix_hint: str = ""


def _mask_dsn(url: str) -> str:
    parsed = urlparse(url)
    if parsed.password:
        masked_netloc = f"{parsed.username or ''}:***@{parsed.hostname}"
        if parsed.port:
            masked_netloc += f":{parsed.port}"
        return parsed._replace(netloc=masked_netloc).geturl()
    return url


async def _check_postgres_and_migrations() -> tuple[str, str, str]:
    pg_health = await check_postgres_health()
    if pg_health != "ok":
        return "fail", pg_health, "Verify DATABASE_URL and ensure PostgreSQL / SQLite file is accessible."
    try:
        from alembic.config import Config
        from alembic.runtime.migration import MigrationContext
        from alembic.script import ScriptDirectory
        from sqlalchemy import create_engine

        from core.config import settings

        cfg = Config("alembic.ini")
        script = ScriptDirectory.from_config(cfg)
        heads = set(script.get_heads())

        sync_url = settings.database_url.replace("+aiosqlite", "").replace("+asyncpg", "")
        eng = create_engine(sync_url)
        try:
            with eng.connect() as conn:
                current = MigrationContext.configure(conn).get_current_revision()
        finally:
            eng.dispose()

        if current in heads:
            return "pass", f"Postgres ok; Alembic at head ({current})", ""
        return (
            "warn",
            f"Postgres ok; Alembic revision '{current}' differs from head {sorted(heads)}",
            "Run `uv run alembic upgrade head` to apply pending database migrations.",
        )
    except Exception as exc:
        return "warn", f"Postgres ok; migration check skipped ({exc})", "Run `uv run alembic upgrade head`."


def _check_supabase_jwks(s: Settings) -> CheckResult:
    auth_cfg = s.auth
    jwks_url = auth_cfg.resolved_supabase_jwks_url
    if not jwks_url:
        return CheckResult("SUPABASE_JWKS", "pass", "Not configured yet (skipped until Phase 3)")
    try:
        resp = httpx.get(jwks_url, timeout=s.retention.probe_timeout_seconds)
        resp.raise_for_status()
        body = resp.json()
        keys = body.get("keys")
        if not isinstance(keys, list) or len(keys) == 0:
            return CheckResult(
                "SUPABASE_JWKS",
                "fail",
                "JWKS JSON missing non-empty 'keys' array",
                "Verify SUPABASE_URL / SUPABASE_JWKS_URL points to your Supabase project auth JWKS endpoint.",
            )
        return CheckResult("SUPABASE_JWKS", "pass", f"Reachable ({len(keys)} keys)")
    except Exception as exc:
        return CheckResult(
            "SUPABASE_JWKS",
            "fail",
            f"Unreachable ({exc})",
            "Check network access and verify SUPABASE_URL / SUPABASE_JWKS_URL.",
        )


def _check_supabase_config(s: Settings) -> list[CheckResult]:
    checks: list[CheckResult] = []
    auth_cfg = s.auth
    if not (
        auth_cfg.supabase_url.strip()
        or auth_cfg.supabase_jwks_url.strip()
        or auth_cfg.supabase_jwt_secret.strip()
    ):
        checks.append(CheckResult("SUPABASE_JWKS", "pass", "Not configured yet (skipped)"))
        return checks

    if s.is_production and auth_cfg.supabase_url.strip() and not auth_cfg.supabase_url.strip().startswith("https://"):
        supa_ex = (Settings.model_fields["supabase_url"].json_schema_extra or {}).get("example", "")
        checks.append(
            CheckResult(
                "SUPABASE_URL",
                "fail",
                "SUPABASE_URL must use HTTPS in production",
                f"Copy the Project URL from Supabase Dashboard -> Settings -> API (example: {supa_ex}).",
            )
        )

    anon = auth_cfg.supabase_anon_key.strip()
    srv = auth_cfg.supabase_service_role_key.strip()
    if anon and srv and anon == srv:
        checks.append(
            CheckResult(
                "SUPABASE_SERVICE_ROLE_KEY",
                "fail",
                "SUPABASE_SERVICE_ROLE_KEY matches SUPABASE_ANON_KEY",
                "Set SUPABASE_SERVICE_ROLE_KEY to the backend-only secret key, never the public anon key.",
            )
        )
    elif not srv:
        checks.append(
            CheckResult(
                "SUPABASE_SERVICE_ROLE_KEY",
                "warn",
                "Not set (DELETE /account cannot remove Supabase Auth user)",
                "Copy service_role secret key from Supabase Dashboard -> Settings -> API into backend .env only.",
            )
        )
    else:
        checks.append(CheckResult("SUPABASE_SERVICE_ROLE_KEY", "pass", "Configured separately from anon key (redacted)"))

    checks.append(_check_supabase_jwks(s))
    return checks


def _looks_placeholder(val: str) -> bool:
    low = val.strip().lower()
    return not low or any(low.startswith(p) for p in _PLACEHOLDER_PREFIXES)


async def run_doctor_async(settings_obj: Settings | None = None, check_models: bool = False) -> tuple[int, list[CheckResult]]:
    results: list[CheckResult] = []
    if settings_obj is None:
        try:
            settings_obj = get_settings()
        except ConfigError as exc:
            results.append(CheckResult("SETTINGS", "fail", str(exc), "Set missing/invalid values in .env"))
            return 1, results

    results.append(CheckResult("APP_ENV", "pass", f"Environment={settings_obj.app_env}"))

    for name in ("GROQ_API_KEY", "GEMINI_API_KEY", "TAVILY_API_KEY"):
        val = getattr(settings_obj, name.lower())
        url = get_field_fix_url(name.lower())
        if _looks_placeholder(val):
            results.append(CheckResult(name, "fail", "Missing or placeholder value", f"Set real {name} from {url}"))
        else:
            results.append(CheckResult(name, "pass", "Configured (redacted)"))

    sec = settings_obj.app_secret_key.strip()
    min_sec = settings_obj.auth.min_app_secret_length
    if len(sec) < min_sec or _looks_placeholder(sec) or "change-me" in sec.lower():
        results.append(
            CheckResult(
                "APP_SECRET_KEY",
                "fail",
                "Weak or default secret key",
                f"Generate >=32 hex chars (min {min_sec}): `python -c \"import secrets; print(secrets.token_hex(32))\"`",
            )
        )
    else:
        results.append(CheckResult("APP_SECRET_KEY", "pass", f"Configured (length={len(sec)})"))

    if settings_obj.auth.legacy_tokens_enabled:
        if settings_obj.is_production:
            results.append(
                CheckResult(
                    "LEGACY_TOKENS",
                    "warn",
                    "Static USER_TOKENS enabled in production; prefer Supabase JWT auth only",
                    "Unset LEGACY_TOKENS_ENABLED or set LEGACY_TOKENS_ENABLED=false in production.",
                )
            )
        else:
            results.append(CheckResult("LEGACY_TOKENS", "pass", "Static USER_TOKENS enabled (non-production)"))
    else:
        results.append(CheckResult("LEGACY_TOKENS", "pass", "Disabled (Supabase/demo auth active)"))

    origins = settings_obj.cors.origins
    if not origins or "*" in origins:
        cors_ex = (Settings.model_fields["cors_origins"].json_schema_extra or {}).get("example", "")
        results.append(
            CheckResult(
                "CORS_ORIGINS",
                "fail",
                "Wildcard or empty CORS_ORIGINS",
                f"Set explicit frontend origin URLs in CORS_ORIGINS (example: {cors_ex}).",
            )
        )
    else:
        results.append(CheckResult("CORS_ORIGINS", "pass", f"{len(origins)} explicit origin(s)"))

    pg_status, pg_detail, pg_hint = await _check_postgres_and_migrations()
    results.append(CheckResult("POSTGRES", pg_status, f"{pg_detail} [{_mask_dsn(settings_obj.database_url)}]", pg_hint))

    redis_status = await check_redis_health()
    if redis_status == "ok":
        results.append(CheckResult("REDIS", "pass", f"ok [{_mask_dsn(settings_obj.redis_url)}]"))
    else:
        results.append(
            CheckResult(
                "REDIS",
                "fail" if settings_obj.is_production else "warn",
                redis_status,
                "Start Redis server or verify REDIS_URL (in dev, in-memory fallback is active).",
            )
        )

    qdrant_status = await check_qdrant_health()
    if qdrant_status == "ok":
        results.append(CheckResult("QDRANT", "pass", f"ok [{settings_obj.qdrant_url}]"))
    else:
        results.append(
            CheckResult(
                "QDRANT",
                "fail" if settings_obj.is_production else "warn",
                qdrant_status,
                "Start Qdrant or verify QDRANT_URL (semantic recall disabled when offline).",
            )
        )

    results.extend(_check_supabase_config(settings_obj))

    if check_models:
        model_res = check_models_live()
        for m_name, m_state in model_res.items():
            if m_state == "ok":
                results.append(CheckResult(f"MODEL_{m_name.upper()}", "pass", "ok"))
            else:
                results.append(
                    CheckResult(
                        f"MODEL_{m_name.upper()}",
                        "fail",
                        m_state,
                        f"Verify {m_name.upper()} API key and model ID in settings.",
                    )
                )

    exit_code = 1 if any(r.status == "fail" for r in results) else 0
    return exit_code, results


def _print_report(results: list[CheckResult]) -> None:
    for r in results:
        tag = r.status.upper()
        print(f"[{tag}] {r.name}: {r.detail}")
        if r.fix_hint and r.status != "pass":
            print(f"       Fix: {r.fix_hint}")


def run_doctor_sync(settings_obj: Settings | None = None, check_models: bool = False) -> int:
    code, results = asyncio.run(run_doctor_async(settings_obj=settings_obj, check_models=check_models))
    _print_report(results)
    return code


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Validate environment, dependencies, and readiness without leaking secrets.")
    parser.add_argument("--check-models", action="store_true", help="Opt-in live model API check (spends minimal tokens)")
    args = parser.parse_args()
    raise SystemExit(run_doctor_sync(check_models=args.check_models))
