import base64
from email.mime.text import MIMEText
from html.parser import HTMLParser

from googleapiclient.discovery import build

from auth.google_auth import GMAIL_READ_SCOPES, GMAIL_SEND_SCOPES, get_google_credentials
from core.config import settings
from core.logger import logger

MAX_EMAIL_BODY_CHARS = settings.google.gmail_max_body_chars


class _HTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self._chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in ("script", "style"):
            self._skip_depth += 1
        elif tag.lower() in ("br", "p", "div", "li", "tr"):
            self._chunks.append("\n")

    def handle_endtag(self, tag):
        if tag.lower() in ("script", "style") and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data):
        if self._skip_depth == 0 and data:
            self._chunks.append(data)

    def get_text(self) -> str:
        lines = [line.strip() for line in "".join(self._chunks).splitlines()]
        return "\n".join(line for line in lines if line)


def sanitize_html_to_text(html_content: str) -> str:
    parser = _HTMLTextExtractor()
    parser.feed(html_content)
    parser.close()
    return parser.get_text()[:MAX_EMAIL_BODY_CHARS]


def _decode_b64(raw_data: str) -> str:
    if not raw_data:
        return ""
    padded = raw_data + "=" * (-len(raw_data) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")


def _extract_body_from_payload(payload: dict) -> str:
    if not payload:
        return ""
    mime = payload.get("mimeType", "")
    body_data = payload.get("body", {}).get("data", "")
    if mime == "text/plain" and body_data:
        return _decode_b64(body_data).strip()[:MAX_EMAIL_BODY_CHARS]
    if mime == "text/html" and body_data:
        return sanitize_html_to_text(_decode_b64(body_data))

    parts = payload.get("parts", [])
    html_fallback = ""
    for part in parts:
        part_mime = part.get("mimeType", "")
        text = _extract_body_from_payload(part)
        if part_mime == "text/plain" and text:
            return text
        if text and not html_fallback:
            html_fallback = text
    return html_fallback[:MAX_EMAIL_BODY_CHARS]


def _service(scopes: list[str]):
    creds = get_google_credentials(scopes=scopes)
    return build("gmail", "v1", credentials=creds)


def send_email(to: str, subject: str, body: str) -> str:
    message = MIMEText(body)
    message["to"] = to
    message["subject"] = subject
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
    _service(GMAIL_SEND_SCOPES).users().messages().send(userId="me", body={"raw": raw}).execute()
    domain = to.split("@")[-1] if "@" in to else "unknown"
    logger.info(f"Email sent (recipient domain: {domain})")
    return f"Email successfully sent to {to} with subject '{subject}'."


def read_emails(max_results: int | None = None, query: str = "") -> list[dict]:
    req_count = max_results if max_results is not None else settings.google.gmail_default_max_results
    cap = settings.google.gmail_max_results_cap
    svc = _service(GMAIL_READ_SCOPES)
    list_kwargs = {"userId": "me", "maxResults": max(1, min(req_count, cap)), "labelIds": ["INBOX"]}
    if query and query.strip():
        list_kwargs["q"] = query.strip()
    results = svc.users().messages().list(**list_kwargs).execute()
    messages = results.get("messages", [])
    snippet_cap = settings.google.gmail_snippet_max_chars
    emails = []
    for msg in messages:
        detail = svc.users().messages().get(
            userId="me",
            id=msg["id"],
            format="metadata",
            metadataHeaders=["From", "Subject", "Date"],
        ).execute()
        headers = {h["name"]: h["value"] for h in detail.get("payload", {}).get("headers", [])}
        emails.append({
            "id": msg["id"],
            "from": headers.get("From", "Unknown"),
            "subject": headers.get("Subject", "No subject"),
            "date": headers.get("Date", ""),
            "snippet": detail.get("snippet", "")[:snippet_cap],
        })
    return emails


def get_email_detail(message_id: str) -> dict:
    svc = _service(GMAIL_READ_SCOPES)
    detail = svc.users().messages().get(userId="me", id=message_id, format="full").execute()
    payload = detail.get("payload", {})
    headers = {h["name"]: h["value"] for h in payload.get("headers", [])}
    body = _extract_body_from_payload(payload) or detail.get("snippet", "")[:MAX_EMAIL_BODY_CHARS]
    return {
        "id": detail.get("id", message_id),
        "from": headers.get("From", "Unknown"),
        "subject": headers.get("Subject", "No subject"),
        "date": headers.get("Date", ""),
        "body": body[:MAX_EMAIL_BODY_CHARS],
    }
