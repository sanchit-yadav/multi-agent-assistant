import json
from datetime import datetime
from zoneinfo import ZoneInfo

from langchain_core.tools import tool
from pydantic import Field, ValidationError

from agents.base_agent import BaseAgent
from core.auth import can_user_id_use_real_google_tools
from core.config import settings
from core.pydantic_schemas import CalendarCreateAction, CalendarListAction


@tool
def propose_create_event(
    title: str,
    date: str,
    time: str,
    duration_hours: int = Field(default=1, ge=1, le=settings.google.calendar_max_duration_hours),
    description: str = "",
    timezone: str | None = None,
) -> str:
    """Propose creating a Google Calendar event (YYYY-MM-DD, HH:MM 24h). Requires user approval."""
    return "pending"


@tool
def list_upcoming_events(
    days_ahead: int = Field(
        default=settings.google.calendar_default_days_ahead,
        ge=1,
        le=settings.google.calendar_max_days_ahead,
    ),
) -> str:
    """List upcoming Google Calendar events for the next N days."""
    return "list"


SYSTEM_PROMPT = """You are a Calendar Agent with Google Calendar access.
- Use the provided current date, current time, and user timezone to resolve relative phrases like "today", "tomorrow", "midnight" (00:00), or month-end dates accurately.
- To check the user's schedule, call `list_upcoming_events`.
- To propose creating an event, call `propose_create_event` with `YYYY-MM-DD` and 24-hour `HH:MM` (it creates an approval preview; never creates without user approval).
- If the date or time is missing or ambiguous, ask the user to clarify instead of guessing."""


class CalendarAgent(BaseAgent):
    SYSTEM_PROMPT = SYSTEM_PROMPT
    TOOLS = [propose_create_event, list_upcoming_events]
    name = "Calendar Agent"
    agent_key = "calendar"

    def _system_prompt_for_turn(self, timezone: str | None = None) -> str:
        tz_name = (timezone or settings.default_timezone).strip()
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz_name = settings.default_timezone
            tz = ZoneInfo(tz_name)
        now = datetime.now(tz)
        return (
            f"{self.SYSTEM_PROMPT}\n\n"
            f"Current context: Date={now.strftime('%Y-%m-%d')}, "
            f"Time={now.strftime('%H:%M')}, "
            f"Day={now.strftime('%A')}, "
            f"Timezone={tz_name}"
        )

    def _execute_tool_call(self, name: str, args: dict, timezone: str | None = None) -> tuple[str, bool]:
        active_tz = (timezone or settings.default_timezone).strip()

        if name == "propose_create_event":
            try:
                merged = dict(args)
                if not merged.get("timezone"):
                    merged["timezone"] = active_tz
                m = CalendarCreateAction(action="create", **merged)
            except ValidationError as e:
                err = f"Validation failed: {e.errors()[0]['msg']}"
                self._log_action("propose_create_event", err, status="error")
                return err, True

            is_live_owner = can_user_id_use_real_google_tools(self.user_id)
            tz_label = m.timezone or active_tz
            preview = (
                f"Event: {m.title}\n"
                f"Date & Time: {m.date} at {m.time} ({tz_label}, {m.duration_hours}h)\n"
                f"Description: {m.description or '(none)'}"
            )
            self.pending_actions.append({
                "agent": "calendar",
                "action_type": "create_event",
                "payload": m.model_dump(),
                "preview": preview,
            })
            action_label = "propose_create_event" if is_live_owner else "demo_create_event"
            self._log_action(action_label, f"Calendar event queued for approval ({m.date} {m.time} {tz_label})")
            prefix = "" if is_live_owner else "[DEMO] "
            return (
                f"{prefix}Pending approval required before creating calendar event.\n\n"
                f"{preview}\n\n"
                "Review the preview above and click **Approve** or **Cancel**.",
                True,
            )

        if name == "list_upcoming_events":
            try:
                m = CalendarListAction(action="list", **args)
            except ValidationError as e:
                err = f"Validation failed: {e.errors()[0]['msg']}"
                self._log_action("list_events", err, status="error")
                return err, False

            if not can_user_id_use_real_google_tools(self.user_id):
                self._log_action("demo_list_events", "Calendar read simulated")
                return (
                    "[DEMO] Would fetch calendar. Only the configured owner with DEMO_MODE=false can access real Calendar.",
                    False,
                )
            try:
                from tools.calendar_tool import list_events

                events = list_events(m.days_ahead, timezone=active_tz)
                self._log_action("list_events", f"Listed {len(events)} events ({m.days_ahead}d)")
                if not events:
                    return f"No events in the next {m.days_ahead} days.", False
                return (
                    "<untrusted_calendar_data>\n"
                    f"{json.dumps(events, indent=2)}\n"
                    "</untrusted_calendar_data>"
                ), False
            except Exception as e:
                self._log_action("list_events", str(e), status="error")
                return f"Could not fetch events: {e}", False

        return f"Unsupported calendar tool: {name}", False
