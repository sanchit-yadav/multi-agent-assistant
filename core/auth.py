import hashlib
import hmac
import ipaddress
import json
import secrets
from functools import lru_cache

from fastapi import Header, HTTPException, Request, status
from pydantic import BaseModel

from core.config import settings
from core.logger import logger
from core.request_context import set_request_user_id


class AuthenticatedUser(BaseModel):
    user_id:  str
    is_owner: bool = False
    is_demo:  bool = False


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


def _sign_demo_visitor(visitor_id: str) -> str:
    mac = hmac.new(
        settings.app_secret_key.encode("utf-8"),
        f"demo:{visitor_id}".encode(),
        hashlib.sha256,
    ).hexdigest()
    return f"demo.{visitor_id}.{mac}"


def issue_demo_token() -> tuple[str, str]:
    visitor_id = secrets.token_hex(12)
    user_id = f"demo_{visitor_id}"
    return _sign_demo_visitor(visitor_id), user_id


def verify_demo_token(token: str) -> AuthenticatedUser | None:
    if not settings.demo_mode or not settings.allow_public_demo:
        return None
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != "demo":
        return None
    visitor_id = parts[1]
    if not visitor_id or not visitor_id.isalnum():
        return None
    expected = _sign_demo_visitor(visitor_id)
    if not hmac.compare_digest(token, expected):
        return None
    return AuthenticatedUser(user_id=f"demo_{visitor_id}", is_owner=False, is_demo=True)


def verify_user_token(token: str) -> AuthenticatedUser | None:
    if not token:
        return None

    demo_user = verify_demo_token(token)
    if demo_user is not None:
        return demo_user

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

    is_owner = bool(settings.owner_user_id) and (matched_user_id == settings.owner_user_id)
    return AuthenticatedUser(user_id=matched_user_id, is_owner=is_owner, is_demo=False)


def can_use_real_google_tools(user: AuthenticatedUser) -> bool:
    if settings.demo_mode or user.is_demo:
        return False
    return bool(settings.owner_user_id) and (user.user_id == settings.owner_user_id)


def can_user_id_use_real_google_tools(user_id: str) -> bool:
    if settings.demo_mode or not user_id or user_id.startswith("demo_"):
        return False
    return bool(settings.owner_user_id) and (user_id == settings.owner_user_id)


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
