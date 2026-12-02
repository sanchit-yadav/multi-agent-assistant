from agents.base_agent import BaseAgent
from core.auth import can_user_id_use_real_google_tools
from core.pydantic_schemas import CalendarCreateAction, CalendarListAction

SYSTEM_PROMPT = """You are a Calendar Agent with Google Calendar access.
CREATE (creates a pending approval preview; never creates without explicit user approval):
{"action":"create","title":"...","date":"YYYY-MM-DD","time":"HH:MM","duration_hours":1,"description":""}
LIST: {"action":"list","days_ahead":7}
For advice reply as text. Always ask for date/time if missing."""


class CalendarAgent(BaseAgent):
    SYSTEM_PROMPT = SYSTEM_PROMPT
    name = "Calendar Agent"
    agent_key = "calendar"

    def _handle_action(self, reply: str) -> str | None:
        m, err = self._parse_and_validate(reply, CalendarCreateAction)
        if err:
            self._log_action("propose_create_event", err, status="error")
            return err
        if m:
            is_live_owner = can_user_id_use_real_google_tools(self.user_id)
            preview = (
                f"Event: {m.title}\n"
                f"Date & Time: {m.date} at {m.time} ({m.duration_hours}h)\n"
                f"Description: {m.description or '(none)'}"
            )
            self.pending_actions.append({
                "agent": "calendar",
                "action_type": "create_event",
                "payload": m.model_dump(),
                "preview": preview,
            })
            action_label = "propose_create_event" if is_live_owner else "demo_create_event"
            self._log_action(action_label, f"Calendar event queued for approval ({m.date} {m.time})")
            prefix = "" if is_live_owner else "[DEMO] "
            return (
                f"{prefix}Pending approval required before creating calendar event.\n\n"
                f"{preview}\n\n"
                "Review the preview above and click **Approve** or **Cancel**."
            )

        m, err = self._parse_and_validate(reply, CalendarListAction)
        if err:
            self._log_action("list_events", err, status="error")
            return err
        if m:
            if not can_user_id_use_real_google_tools(self.user_id):
                self._log_action("demo_list_events", "Calendar read simulated")
                return "[DEMO] Would fetch calendar. Only the configured owner with DEMO_MODE=false can access real Calendar."
            try:
                from tools.calendar_tool import list_events

                events = list_events(m.days_ahead)
                self._log_action("list_events", f"Listed {len(events)} events ({m.days_ahead}d)")
                if not events:
                    return f"No events in next {m.days_ahead} days."
                lines = ["<untrusted_calendar_data>"]
                lines.extend([f"• {e['title']} — {e['start']}" for e in events])
                lines.append("</untrusted_calendar_data>")
                return "\n".join(lines)
            except Exception as e:
                self._log_action("list_events", str(e), status="error")
                return f"Could not fetch events: {e}"
        return None
