import hashlib
import hmac
import ipaddress
import json
import secrets
import threading
import time
from functools import lru_cache

import httpx
import jwt
from fastapi import Header, HTTPException, Request, status
from jwt import PyJWKClient, PyJWTError
from pydantic import BaseModel

from core.config import settings
from core.logger import logger
from core.request_context import set_request_user_id

_ASYMMETRIC_ALGS = frozenset({"RS256", "RS384", "RS512", "ES256", "ES384", "ES512", "PS256", "EdDSA"})
_SYMMETRIC_ALGS = frozenset({"HS256", "HS384", "HS512"})

_JWKS_LOCK = threading.Lock()
_JWKS_CLIENT: PyJWKClient | None = None
_JWKS_CACHE_KEY: tuple[str, int, float, int] | None = None


class AuthenticatedUser(BaseModel):
    user_id:     str
    is_owner:    bool = False
    is_demo:     bool = False
    auth_method: str = "token"


def clear_jwks_client_cache() -> None:
    global _JWKS_CLIENT, _JWKS_CACHE_KEY
    with _JWKS_LOCK:
        _JWKS_CLIENT = None
        _JWKS_CACHE_KEY = None


def _get_jwks_client() -> PyJWKClient | None:
    global _JWKS_CLIENT, _JWKS_CACHE_KEY
    auth_cfg = settings.auth
    jwks_url = auth_cfg.resolved_supabase_jwks_url
    if not jwks_url:
        return None
    key = (
        jwks_url,
        auth_cfg.supabase_jwks_cache_ttl_seconds,
        auth_cfg.supabase_jwks_timeout_seconds,
        auth_cfg.supabase_jwks_cooldown_seconds,
    )
    with _JWKS_LOCK:
        if _JWKS_CLIENT is None or _JWKS_CACHE_KEY != key:
            _JWKS_CLIENT = PyJWKClient(
                uri=jwks_url,
                cache_jwk_set=True,
                lifespan=key[1],
                timeout=key[2],
                cooldown_duration=key[3],
            )
            _JWKS_CACHE_KEY = key
        return _JWKS_CLIENT


def _parse_token_map(raw: str) -> dict[str, str]:
    if not raw or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return {str(k): str(v) for k, v in parsed.items() if k and v}
    except json.JSONDecodeError:
        pass
    mapping: dict[str, str] = {}
    for pair in raw.split(","):
        if ":" in pair:
            uid, tok = pair.split(":", 1)
            uid, tok = uid.strip(), tok.strip()
            if uid and tok:
                mapping[tok] = uid
    return mapping


def _hash_token(token: str) -> str:
    return "sha256:" + hashlib.sha256(token.encode("utf-8")).hexdigest()


def _sign_demo_visitor(visitor_id: str, exp_ts: int) -> str:
    mac = hmac.new(
        settings.app_secret_key.encode("utf-8"),
        f"demo:{visitor_id}:{exp_ts}".encode(),
        hashlib.sha256,
    ).hexdigest()
    return f"demo.{visitor_id}.{exp_ts}.{mac}"


def issue_demo_token() -> tuple[str, str]:
    visitor_id = secrets.token_hex(12)
    exp_ts = int(time.time()) + settings.auth.demo_token_ttl_seconds
    user_id = f"demo_{visitor_id}"
    return _sign_demo_visitor(visitor_id, exp_ts), user_id


def verify_demo_token(token: str) -> AuthenticatedUser | None:
    if not settings.demo_mode or not settings.allow_public_demo:
        return None
    parts = token.split(".")
    if len(parts) != 4 or parts[0] != "demo":
        return None
    visitor_id, exp_str = parts[1], parts[2]
    if not visitor_id or not visitor_id.isalnum():
        return None
    try:
        exp_ts = int(exp_str)
    except ValueError:
        return None
    expected = _sign_demo_visitor(visitor_id, exp_ts)
    if not hmac.compare_digest(token, expected):
        return None
    if int(time.time()) > exp_ts:
        return None
    return AuthenticatedUser(
        user_id=f"demo_{visitor_id}",
        is_owner=False,
        is_demo=True,
        auth_method="demo",
    )


def verify_supabase_jwt(token: str) -> AuthenticatedUser | None:
    if not token or token.count(".") != 2:
        return None
    auth_cfg = settings.auth
    has_jwks = bool(auth_cfg.resolved_supabase_jwks_url)
    has_secret = bool(auth_cfg.supabase_jwt_secret.strip())
    if not has_jwks and not has_secret:
        return None

    try:
        header = jwt.get_unverified_header(token)
        alg = str(header.get("alg") or "")
        if not alg or alg.lower() == "none" or alg not in auth_cfg.supabase_jwt_algorithms:
            return None

        if alg in _SYMMETRIC_ALGS:
            if not has_secret:
                return None
            verify_key = auth_cfg.supabase_jwt_secret
        elif alg in _ASYMMETRIC_ALGS:
            jwks_client = _get_jwks_client()
            if jwks_client is None:
                return None
            verify_key = jwks_client.get_signing_key_from_jwt(token).key
        else:
            return None

        issuer = auth_cfg.resolved_supabase_jwt_issuer or None
        audience = auth_cfg.supabase_jwt_audience.strip() or None
        options = {
            "verify_signature": True,
            "verify_exp": True,
            "verify_iss": bool(issuer),
            "verify_aud": bool(audience),
            "require": auth_cfg.supabase_required_claims,
        }
        claims = jwt.decode(
            token,
            verify_key,
            algorithms=[alg],
            issuer=issuer,
            audience=audience,
            leeway=auth_cfg.supabase_jwt_leeway_seconds,
            options=options,
        )
    except (PyJWTError, Exception):
        return None

    sub = str(claims.get("sub") or "").strip()
    if not sub or sub.startswith("demo_"):
        return None

    owner_id = auth_cfg.owner_user_id.strip()
    is_owner = bool(owner_id) and hmac.compare_digest(sub, owner_id)
    return AuthenticatedUser(
        user_id=sub,
        is_owner=is_owner,
        is_demo=False,
        auth_method="supabase",
    )


def verify_user_token(token: str) -> AuthenticatedUser | None:
    if not token:
        return None

    demo_user = verify_demo_token(token)
    if demo_user is not None:
        return demo_user

    supabase_user = verify_supabase_jwt(token)
    if supabase_user is not None:
        return supabase_user

    if not settings.auth.legacy_tokens_enabled:
        return None

    token_map = _parse_token_map(settings.user_tokens)
    token_hash = _hash_token(token)
    matched_user_id: str | None = None

    for configured_key, uid in token_map.items():
        if configured_key.startswith("sha256:"):
            if hmac.compare_digest(token_hash, configured_key):
                matched_user_id = uid
        elif hmac.compare_digest(token, configured_key):
            matched_user_id = uid

    if not matched_user_id:
        return None

    is_owner = bool(settings.owner_user_id) and hmac.compare_digest(matched_user_id, settings.owner_user_id)
    return AuthenticatedUser(
        user_id=matched_user_id,
        is_owner=is_owner,
        is_demo=False,
        auth_method="token",
    )


async def delete_supabase_auth_user(user_id: str) -> tuple[bool, str]:
    """Delete a Supabase Auth account via the server-side admin endpoint using service_role."""
    auth_cfg = settings.auth
    base_url = auth_cfg.supabase_url.strip().rstrip("/")
    srv_key = auth_cfg.supabase_service_role_key.strip()
    if not base_url or not srv_key:
        return False, "SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY is not configured on backend."
    url = f"{base_url}/auth/v1/admin/users/{user_id}"
    headers = {"apikey": srv_key, "Authorization": f"Bearer {srv_key}"}
    try:
        async with httpx.AsyncClient(timeout=auth_cfg.supabase_jwks_timeout_seconds) as client:
            resp = await client.delete(url, headers=headers)
        if resp.status_code in (200, 204, 404):
            return True, ""
        return False, f"Supabase admin API returned HTTP {resp.status_code}"
    except Exception as exc:
        logger.warning(f"Supabase admin delete failed: {exc}")
        return False, str(exc)


def can_use_real_google_tools(user: AuthenticatedUser) -> bool:
    if settings.demo_mode or user.is_demo:
        return False
    return bool(settings.owner_user_id) and hmac.compare_digest(user.user_id, settings.owner_user_id)


def can_user_id_use_real_google_tools(user_id: str) -> bool:
    if settings.demo_mode or not user_id or user_id.startswith("demo_"):
        return False
    return bool(settings.owner_user_id) and hmac.compare_digest(user_id, settings.owner_user_id)


async def get_current_user(
    authorization: str | None = Header(default=None),
    x_auth_token: str | None = Header(default=None),
) -> AuthenticatedUser:
    token = ""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif x_auth_token:
        token = x_auth_token.strip()

    user = verify_user_token(token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide a valid Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    set_request_user_id(user.user_id)
    return user


@lru_cache(maxsize=8)
def _parse_trusted_proxies(raw: str) -> tuple:
    nets = []
    for entry in raw.split(","):
        item = entry.strip()
        if not item:
            continue
        try:
            nets.append(ipaddress.ip_network(item, strict=False))
        except ValueError:
            logger.warning(f"Ignoring invalid trusted proxy entry: {item}")
    return tuple(nets)


def _is_trusted_proxy(ip_str: str) -> bool:
    nets = _parse_trusted_proxies(settings.trusted_proxies)
    if not nets or not ip_str:
        return False
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return any(addr in net for net in nets)


def extract_client_ip(request: Request) -> str:
    peer = request.client.host if request.client and request.client.host else "unknown"
    if _is_trusted_proxy(peer):
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            candidate = xff.split(",")[0].strip()
            try:
                ipaddress.ip_address(candidate)
                return candidate
            except ValueError:
                pass
        x_real = request.headers.get("x-real-ip", "").strip()
        if x_real:
            try:
                ipaddress.ip_address(x_real)
                return x_real
            except ValueError:
                pass
    return peer
