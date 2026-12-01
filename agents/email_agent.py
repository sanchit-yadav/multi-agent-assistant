from typing import Optional
from agents.base_agent import BaseAgent
from core.pydantic_schemas import EmailSendAction, EmailReadAction
from core.config import settings

SYSTEM_PROMPT = """You are a professional Email Agent connected to real Gmail.
SEND: {"action": "send", "to": "email", "subject": "subject", "body": "body"}
READ: {"action": "read"}
For drafting only reply as text. Always ask for recipient if not provided."""

class EmailAgent(BaseAgent):
    SYSTEM_PROMPT = SYSTEM_PROMPT
    name = "Email Agent"

    def _handle_action(self, reply: str) -> Optional[str]:
        if settings.demo_mode:
            try:
                import json; d = json.loads(reply)
                if d.get("action") == "send":
                    return f"[DEMO] Would send to {d.get('to')} — Subject: '{d.get('subject')}'"
                if d.get("action") == "read":
                    return "[DEMO] Would fetch inbox. Set DEMO_MODE=false for real emails."
            except Exception: pass
            return None
        m, err = self._parse_and_validate(reply, EmailSendAction)
        if err: return err
        if m:
            try:
                from tools.gmail_tool import send_email
                res = send_email(m.to, m.subject, m.body)
                self._log_action("send_email", f"To: {m.to}")
                return f"Email sent to {m.to}.\n\nSubject: {m.subject}\n\n{m.body}"
            except Exception as e:
                return f"Failed to send: {str(e)}\n\nDraft:\n{m.body}"
        m, err = self._parse_and_validate(reply, EmailReadAction)
        if m:
            try:
                from tools.gmail_tool import read_emails
                emails = read_emails(5)
                if not emails: return "Inbox is empty."
                lines = ["Latest emails:\n"]
                for i, e in enumerate(emails, 1):
                    lines.append(f"{i}. From: {e['from']} | Subject: {e['subject']}")
                return "\n".join(lines)
            except Exception as e:
                return f"Could not read inbox: {e}"
        return None