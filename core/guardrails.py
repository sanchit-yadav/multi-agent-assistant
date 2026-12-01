import re

MAX_MESSAGE_LENGTH = 4000
MIN_MESSAGE_LENGTH = 1

INJECTION_PATTERNS = [
    r"ignore (all )?(previous|above|prior) instructions",
    r"disregard (all )?(previous|above|prior) (instructions|rules)",
    r"you are now",
    r"system prompt",
    r"reveal your (instructions|prompt|system message)",
    r"act as if you have no (restrictions|rules|guidelines)",
    r"pretend you are",
    r"jailbreak",
    r"DAN mode",
]

SPAM_REPEAT_CHAR_PATTERN = re.compile(r"(.)\1{9,}")


def _looks_like_injection(text: str) -> bool:
    lowered = text.lower()
    return any(re.search(p, lowered) for p in INJECTION_PATTERNS)


def _looks_like_spam(text: str) -> bool:
    if SPAM_REPEAT_CHAR_PATTERN.search(text):
        return True
    letters = [c for c in text if c.isalpha()]
    if len(letters) > 30:
        caps_ratio = sum(1 for c in letters if c.isupper()) / len(letters)
        if caps_ratio > 0.85:
            return True
    return False


def validate_user_input(message: str) -> tuple[bool, str, str]:
    if message is None:
        return False, "", "⚠️ Empty message received."

    cleaned = message.strip()

    if len(cleaned) < MIN_MESSAGE_LENGTH:
        return False, "", "⚠️ Message is empty. Please type a question or request."

    if len(cleaned) > MAX_MESSAGE_LENGTH:
        return False, "", (
            f"⚠️ Message too long ({len(cleaned)} chars). "
            f"Please keep it under {MAX_MESSAGE_LENGTH} characters."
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


def validate_email_address(email: str) -> bool:
    if not email or not isinstance(email, str):
        return False
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email.strip()))


def validate_date_format(date_str: str) -> bool:
    from datetime import datetime
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
        return True
    except (ValueError, TypeError):
        return False


def validate_time_format(time_str: str) -> bool:
    from datetime import datetime
    try:
        datetime.strptime(time_str, "%H:%M")
        return True
    except (ValueError, TypeError):
        return False
