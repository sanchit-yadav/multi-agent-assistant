import hashlib
import ipaddress
import json
from datetime import UTC, datetime

from fastapi import HTTPException, status

from core.auth import AuthenticatedUser, can_use_real_google_tools
from core.config import settings
from db.redis_client import (
    decrement_counter,
    get_rate_limit_count,
    get_runtime_flag_override,
    increment_counter_by,
)


class SpendingCapExceededError(HTTPException):
    """Raised with HTTP 429 when daily app-wide or per-user spending limits are reached."""

    def __init__(self, detail: str):
        super().__init__(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=detail)


def anonymize_client_ip(ip_str: str) -> str:
    """Mask host bits on IPv4 (/24) or IPv6 (/48) when audit IP anonymization is enabled."""
    raw = (ip_str or "").strip()
    if not raw or raw == "unknown":
        return ""
    if not settings.guardrails.audit_anonymize_ip:
        return raw[:64]
    try:
        addr = ipaddress.ip_address(raw)
    except ValueError:
        return raw[:64]
    if isinstance(addr, ipaddress.IPv4Address):
        net = ipaddress.IPv4Network(f"{addr}/24", strict=False)
        return str(net.network_address)
    net6 = ipaddress.IPv6Network(f"{addr}/48", strict=False)
    return str(net6.network_address)


def hash_request_payload(endpoint: str, payload: object) -> str:
    serialized = json.dumps({"endpoint": endpoint, "payload": payload}, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def validate_live_email_recipient(recipient: str) -> tuple[bool, str]:
    """Enforce optional recipient domain allowlist for live non-demo Gmail writes."""
    allowed_domains = settings.auth.allowed_recipient_domains
    if not allowed_domains:
        return True, ""
    addr = (recipient or "").strip().lower()
    if "@" not in addr:
        return False, "Invalid recipient email address."
    domain = addr.split("@", 1)[1]
    if domain in allowed_domains or addr in allowed_domains:
        return True, ""
    return False, f"Recipient domain '{domain}' is outside ALLOWED_RECIPIENT_DOMAINS policy."


def can_use_real_google_tools_effective(
    user: AuthenticatedUser,
    *,
    live_tools_override: bool | None = None,
    demo_mode_override: bool | None = None,
) -> bool:
    live_enabled = settings.auth.live_tools_enabled if live_tools_override is None else live_tools_override
    demo_active = settings.demo_mode if demo_mode_override is None else demo_mode_override
    if not live_enabled or demo_active:
        return False
    return can_use_real_google_tools(user)


async def get_effective_runtime_flags() -> dict[str, bool]:
    """Resolve runtime kill switches, honoring optional Redis overrides without redeploy."""
    overrides = {
        name: await get_runtime_flag_override(name)
        for name in ("allow_public_demo", "live_tools_enabled", "maintenance_read_only", "demo_mode")
    }
    return {
        "allow_public_demo": settings.allow_public_demo if overrides["allow_public_demo"] is None else overrides["allow_public_demo"],
        "live_tools_enabled": settings.auth.live_tools_enabled if overrides["live_tools_enabled"] is None else overrides["live_tools_enabled"],
        "maintenance_read_only": settings.auth.maintenance_read_only if overrides["maintenance_read_only"] is None else overrides["maintenance_read_only"],
        "demo_mode": settings.demo_mode if overrides["demo_mode"] is None else overrides["demo_mode"],
    }


def _today_tag() -> str:
    return datetime.now(UTC).strftime("%Y%m%d")


def _cap_limits() -> dict[str, tuple[int, int]]:
    rl = settings.rate_limit
    return {
        "llm_calls": (rl.daily_user_llm_calls_limit, rl.daily_app_llm_calls_limit),
        "tokens": (rl.daily_user_tokens_limit, rl.daily_app_tokens_limit),
        "searches": (rl.daily_user_searches_limit, rl.daily_app_searches_limit),
        "embeddings": (rl.daily_user_embeddings_limit, rl.daily_app_embeddings_limit),
    }


async def check_spending_caps(user_id: str, metrics: tuple[str, ...] = ("llm_calls", "tokens")) -> None:
    day = _today_tag()
    limits = _cap_limits()
    for metric in metrics:
        if metric not in limits:
            continue
        user_lim, app_lim = limits[metric]
        user_used = await get_rate_limit_count(f"cap:user:{user_id}:{metric}:{day}")
        if user_used >= user_lim:
            raise SpendingCapExceededError(
                f"Daily per-user spending cap reached for {metric} ({user_used}/{user_lim})."
            )
        app_used = await get_rate_limit_count(f"cap:app:{metric}:{day}")
        if app_used >= app_lim:
            raise SpendingCapExceededError(
                f"Daily application spending cap reached for {metric} ({app_used}/{app_lim})."
            )


async def record_spending(
    user_id: str,
    *,
    llm_calls: int = 0,
    tokens: int = 0,
    searches: int = 0,
    embeddings: int = 0,
) -> None:
    day = _today_tag()
    win = settings.rate_limit.spending_window_seconds
    deltas = {
        "llm_calls": llm_calls,
        "tokens": tokens,
        "searches": searches,
        "embeddings": embeddings,
    }
    for metric, amount in deltas.items():
        if amount <= 0:
            continue
        await increment_counter_by(f"cap:user:{user_id}:{metric}:{day}", amount=amount, window=win)
        await increment_counter_by(f"cap:app:{metric}:{day}", amount=amount, window=win)


async def get_spending_status(user_id: str) -> dict:
    day = _today_tag()
    limits = _cap_limits()
    metrics_out: dict[str, dict] = {}
    any_app_exhausted = False
    for metric, (user_lim, app_lim) in limits.items():
        u_val = await get_rate_limit_count(f"cap:user:{user_id}:{metric}:{day}")
        a_val = await get_rate_limit_count(f"cap:app:{metric}:{day}")
        if a_val >= app_lim:
            any_app_exhausted = True
        metrics_out[metric] = {
            "user_used": u_val,
            "user_limit": user_lim,
            "app_used": a_val,
            "app_limit": app_lim,
        }
    return {"date_utc": day, "app_capped": any_app_exhausted, "metrics": metrics_out}


async def acquire_stream_slot(user_id: str) -> str:
    bucket = f"streams:{user_id}"
    cap = settings.rate_limit.max_concurrent_streams_per_user
    win = max(60, int(settings.app.ui_stream_timeout_seconds) + 30)
    current = await increment_counter_by(bucket, amount=1, window=win)
    if current > cap:
        await decrement_counter(bucket)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Concurrent SSE stream limit reached ({cap} active streams per user).",
        )
    return bucket


async def release_stream_slot(bucket: str) -> None:
    await decrement_counter(bucket)
