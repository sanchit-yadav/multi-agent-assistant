import httpx

from core.config import settings
from core.logger import logger


async def verify_turnstile_token(token: str | None, remote_ip: str | None = None) -> tuple[bool, str]:
    """Validate a Cloudflare Turnstile token server-side when CAPTCHA_ENABLED=true."""
    auth_cfg = settings.auth
    if not auth_cfg.captcha_enabled:
        return True, ""

    clean_tok = (token or "").strip()
    if not clean_tok:
        return False, "CAPTCHA verification token is required."

    secret = auth_cfg.turnstile_secret_key.strip()
    if not secret:
        logger.error("CAPTCHA_ENABLED=true but TURNSTILE_SECRET_KEY is missing")
        return False, "Server CAPTCHA secret is not configured."

    payload = {"secret": secret, "response": clean_tok}
    if remote_ip and remote_ip != "unknown":
        payload["remoteip"] = remote_ip

    try:
        async with httpx.AsyncClient(timeout=auth_cfg.turnstile_timeout_seconds) as client:
            resp = await client.post(auth_cfg.turnstile_verify_url, data=payload)
            resp.raise_for_status()
            body = resp.json()
        if body.get("success") is True:
            return True, ""
        codes = ", ".join(str(c) for c in (body.get("error-codes") or ["verification_failed"]))
        return False, f"CAPTCHA verification failed ({codes})."
    except Exception as exc:
        logger.warning(f"Turnstile verification request failed: {exc}")
        return False, "CAPTCHA verification service unavailable."
