import json

from agents.base_agent import BaseAgent
from core.config import settings
from core.pydantic_schemas import EmailReadAction, EmailSendAction

SYSTEM_PROMPT = """You are a professional Email Agent connected to real Gmail.
SEND: {"action": "send", "to": "email", "subject": "subject", "body": "body"}
READ: {"action": "read"}
For drafting only reply as text. Always ask for recipient if not provided."""


class EmailAgent(BaseAgent):
    SYSTEM_PROMPT = SYSTEM_PROMPT
    name = "Email Agent"
    agent_key = "email"

    def _handle_action(self, reply: str) -> str | None:
        if settings.demo_mode:
            try:
                d = json.loads(reply)
                if d.get("action") == "send":
                    self._log_action("demo_send_email", f"To: {d.get('to')}")
                    return f"[DEMO] Would send to {d.get('to')} — Subject: '{d.get('subject')}'"
                if d.get("action") == "read":
                    self._log_action("demo_read_emails", "Inbox read simulated")
                    return "[DEMO] Would fetch inbox. Set DEMO_MODE=false for real emails."
            except Exception:
                pass
            return None

        m, err = self._parse_and_validate(reply, EmailSendAction)
        if err:
            self._log_action("send_email", err, status="error")
            return err
        if m:
            try:
                from tools.gmail_tool import send_email
                send_email(m.to, m.subject, m.body)
                self._log_action("send_email", f"To: {m.to} | Subject: {m.subject}")
                return f"Email sent to {m.to}.\n\nSubject: {m.subject}\n\n{m.body}"
            except Exception as e:
                self._log_action("send_email", str(e), status="error")
                return f"Failed to send: {str(e)}\n\nDraft:\n{m.body}"

        m, err = self._parse_and_validate(reply, EmailReadAction)
        if err:
            self._log_action("read_emails", err, status="error")
            return err
        if m:
            try:
                from tools.gmail_tool import read_emails
                emails = read_emails(5)
                self._log_action("read_emails", f"Fetched {len(emails)} emails")
                if not emails:
                    return "Inbox is empty."
                lines = ["Latest emails:\n"]
                for i, e in enumerate(emails, 1):
                    lines.append(f"{i}. From: {e['from']} | Subject: {e['subject']}")
                return "\n".join(lines)
            except Exception as e:
                self._log_action("read_emails", str(e), status="error")
                return f"Could not read inbox: {e}"
        return None
