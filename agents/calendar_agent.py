import json

from agents.base_agent import BaseAgent
from core.config import settings
from core.pydantic_schemas import CalendarCreateAction, CalendarListAction

SYSTEM_PROMPT = """You are a Calendar Agent with Google Calendar access.
CREATE: {"action":"create","title":"...","date":"YYYY-MM-DD","time":"HH:MM","duration_hours":1,"description":""}
LIST: {"action":"list","days_ahead":7}
For advice reply as text. Always ask for date/time if missing."""


class CalendarAgent(BaseAgent):
    SYSTEM_PROMPT = SYSTEM_PROMPT
    name = "Calendar Agent"
    agent_key = "calendar"

    def _handle_action(self, reply: str) -> str | None:
        if settings.demo_mode:
            try:
                d = json.loads(reply)
                if d.get("action") == "create":
                    self._log_action("demo_create_event", f"{d.get('title')} on {d.get('date')} {d.get('time')}")
                    return f"[DEMO] Would create '{d.get('title')}' on {d.get('date')} at {d.get('time')}"
                if d.get("action") == "list":
                    self._log_action("demo_list_events", "Calendar read simulated")
                    return "[DEMO] Would fetch calendar. Set DEMO_MODE=false for real events."
            except Exception:
                pass
            return None

        m, err = self._parse_and_validate(reply, CalendarCreateAction)
        if err:
            self._log_action("create_event", err, status="error")
            return err
        if m:
            try:
                from tools.calendar_tool import create_event
                res = create_event(m.title, m.date, m.time, m.duration_hours, m.description)
                self._log_action("create_event", f"{m.title} ({m.date} {m.time})")
                return f"Event created! {res}"
            except Exception as e:
                self._log_action("create_event", str(e), status="error")
                return f"Could not create event: {e}"

        m, err = self._parse_and_validate(reply, CalendarListAction)
        if err:
            self._log_action("list_events", err, status="error")
            return err
        if m:
            try:
                from tools.calendar_tool import list_events
                events = list_events(m.days_ahead)
                self._log_action("list_events", f"Listed {len(events)} events ({m.days_ahead}d)")
                if not events:
                    return f"No events in next {m.days_ahead} days."
                return "\n".join([f"• {e['title']} — {e['start']}" for e in events])
            except Exception as e:
                self._log_action("list_events", str(e), status="error")
                return f"Could not fetch events: {e}"
        return None
