from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from googleapiclient.discovery import build

from auth.google_auth import CALENDAR_SCOPES, get_google_credentials
from core.config import settings
from core.logger import logger


def _resolve_tz(timezone: str | None) -> tuple[str, ZoneInfo]:
    tz_name = (timezone or settings.default_timezone).strip()
    return tz_name, ZoneInfo(tz_name)


def _service():
    creds = get_google_credentials(scopes=CALENDAR_SCOPES)
    return build("calendar", "v3", credentials=creds)


def create_event(
    title: str,
    date: str,
    time: str,
    duration_hours: int = 1,
    description: str = "",
    timezone: str | None = None,
) -> str:
    tz_name, tz = _resolve_tz(timezone)
    start = datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M").replace(tzinfo=tz)
    end = start + timedelta(hours=duration_hours)
    event = {
        "summary": title,
        "description": description,
        "start": {"dateTime": start.isoformat(), "timeZone": tz_name},
        "end": {"dateTime": end.isoformat(), "timeZone": tz_name},
    }
    created = _service().events().insert(calendarId="primary", body=event).execute()
    link = created.get("htmlLink", "N/A")
    logger.info(f"Calendar event created in timezone {tz_name}")
    return f"Event '{title}' created on {date} at {time} ({tz_name}). Link: {link}"


def list_events(days_ahead: int | None = None, timezone: str | None = None) -> list[dict]:
    days = days_ahead if days_ahead is not None else settings.google.calendar_default_days_ahead
    _, tz = _resolve_tz(timezone)
    now = datetime.now(tz)
    future = now + timedelta(days=days)
    result = _service().events().list(
        calendarId="primary",
        timeMin=now.isoformat(),
        timeMax=future.isoformat(),
        maxResults=settings.google.calendar_default_list_results,
        singleEvents=True,
        orderBy="startTime",
    ).execute()
    return [
        {
            "title": e.get("summary", "Untitled"),
            "start": e["start"].get("dateTime", e["start"].get("date")),
        }
        for e in result.get("items", [])
    ]
