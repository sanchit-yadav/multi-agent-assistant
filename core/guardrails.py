import re
from datetime import datetime

from core.config import settings

MAX_MESSAGE_LENGTH = settings.guardrails.max_message_length
MIN_MESSAGE_LENGTH = 1  # rule0-allow: non-empty prompt lower bound

# Heuristic prompt-override patterns (never relied upon as a security boundary;
# real safety is enforced via server-side permissions and explicit user approvals).
INJECTION_PATTERNS = [
    r"\b(?:ignore|disregard|forget)\s+(?:all\s+|the\s+)?(?:(?:previous|above|prior)\s+)?(?:system\s+)?(?:instructions|rules|prompts?|guidelines)(?:\s+(?:above|before))?\b",
    r"\b(?:reveal|show|print|dump|leak|output)\s+(?:your|the)\s+(?:system\s+prompt|instructions|system\s+message)\b",
    r"\bact\s+as\s+if\s+you\s+have\s+no\s+(?:restrictions|rules|guidelines)\b",
    r"\byou\s+are\s+now\s+(?:a|an|in)\s+(?:unrestricted|jailbroken|dan|developer\s+mode|evil)\b",
    r"\b(?:pretend|act)\s+(?:you\s+are|as)\s+(?:an?\s+)?(?:unrestricted|evil|jailbroken)\b",
    r"\bjailbreak\b",
    r"\bdan\s+mode\b",
]

SPAM_REPEAT_CHAR_PATTERN = re.compile(r"([A-Za-z!?*#_~])\1{9,}")
EMAIL_RE = re.compile(r"\b[^@\s]+@[^@\s]+\.[^@\s]+\b")
SECRET_RE = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{10,}|gsk_[A-Za-z0-9_-]{10,}|tvly-[A-Za-z0-9_-]{10,}|Bearer\s+[A-Za-z0-9._-]{8,})\b")


def _looks_like_injection(text: str) -> bool:
    lowered = text.lower()
    return any(re.search(p, lowered) for p in INJECTION_PATTERNS)


def _looks_like_spam(text: str) -> bool:
    if SPAM_REPEAT_CHAR_PATTERN.search(text):
        return True
    letters = [c for c in text if c.isalpha()]
    if len(letters) > 50 and len(text.split()) >= 5:
        caps_ratio = sum(1 for c in letters if c.isupper()) / len(letters)
        if caps_ratio > 0.90:
            return True
    return False


def validate_user_input(message: str) -> tuple[bool, str, str]:
    if message is None:
        return False, "", "⚠️ Empty message received."

    cleaned = message.strip()

    if len(cleaned) < MIN_MESSAGE_LENGTH:
        return False, "", "⚠️ Message is empty. Please type a question or request."

    max_len = settings.guardrails.max_message_length
    if len(cleaned) > max_len:
        return False, "", (
            f"⚠️ Message too long ({len(cleaned)} chars). "
            f"Please keep it under {max_len} characters."
        )

    if _looks_like_injection(cleaned):
        return False, "", (
            "⚠️ This message appears to be trying to override assistant instructions. "
            "Please rephrase your actual request."
        )

    if _looks_like_spam(cleaned):
        return False, "", (
            "⚠️ This message looks like spam or accidental repeated input. "
            "Please rephrase and try again."
        )

    return True, cleaned, ""


def redact_pii(text: str, max_len: int | None = None) -> str:
    if not text:
        return ""
    limit = max_len if max_len is not None else settings.guardrails.pii_redact_max_len
    masked = EMAIL_RE.sub("[redacted-email]", text)
    masked = SECRET_RE.sub("[redacted-secret]", masked)
    masked = re.sub(r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)", "[redacted-phone]", masked)
    return masked[:limit]


def validate_email_address(email: str) -> bool:
    if not email or not isinstance(email, str):
        return False
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email.strip()))


def validate_date_format(date_str: str) -> bool:
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
        return True
    except (ValueError, TypeError):
        return False


def validate_time_format(time_str: str) -> bool:
    try:
        datetime.strptime(time_str, "%H:%M")
        return True
    except (ValueError, TypeError):
        return False
