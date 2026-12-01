from typing import Optional
from agents.base_agent import BaseAgent
from core.pydantic_schemas import CalendarCreateAction, CalendarListAction
from core.config import settings

SYSTEM_PROMPT = """You are a Calendar Agent with Google Calendar access.
CREATE: {"action":"create","title":"...","date":"YYYY-MM-DD","time":"HH:MM","duration_hours":1,"description":""}
LIST: {"action":"list","days_ahead":7}
For advice reply as text. Always ask for date/time if missing."""

class CalendarAgent(BaseAgent):
    SYSTEM_PROMPT = SYSTEM_PROMPT
    name = "Calendar Agent"

    def _handle_action(self, reply: str) -> Optional[str]:
        if settings.demo_mode:
            try:
                import json; d = json.loads(reply)
                if d.get("action") == "create":
                    return f"[DEMO] Would create '{d.get('title')}' on {d.get('date')} at {d.get('time')}"
                if d.get("action") == "list":
                    return "[DEMO] Would fetch calendar. Set DEMO_MODE=false for real events."
            except Exception: pass
            return None
        m, err = self._parse_and_validate(reply, CalendarCreateAction)
        if err: return err
        if m:
            try:
                from tools.calendar_tool import create_event
                res = create_event(m.title, m.date, m.time, m.duration_hours, m.description)
                self._log_action("create_event", m.title)
                return f"Event created! {res}"
            except Exception as e:
                return f"Could not create event: {e}"
        m, err = self._parse_and_validate(reply, CalendarListAction)
        if m:
            try:
                from tools.calendar_tool import list_events
                events = list_events(m.days_ahead)
                if not events: return f"No events in next {m.days_ahead} days."
                return "\n".join([f"• {e['title']} — {e['start']}" for e in events])
            except Exception as e:
                return f"Could not fetch events: {e}"
        return None