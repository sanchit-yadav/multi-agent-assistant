from agents.base_agent import BaseAgent
from core.auth import can_user_id_use_real_google_tools
from core.pydantic_schemas import EmailReadAction, EmailSendAction

SYSTEM_PROMPT = """You are a professional Email Agent connected to Gmail.
SEND (creates a pending approval preview; never sends without explicit user approval):
{"action": "send", "to": "email", "subject": "subject", "body": "body"}
READ: {"action": "read"}
For drafting only reply as text. Always ask for recipient if not provided."""


class EmailAgent(BaseAgent):
    SYSTEM_PROMPT = SYSTEM_PROMPT
    name = "Email Agent"
    agent_key = "email"

    def _handle_action(self, reply: str) -> str | None:
        m, err = self._parse_and_validate(reply, EmailSendAction)
        if err:
            self._log_action("propose_send_email", err, status="error")
            return err
        if m:
            is_live_owner = can_user_id_use_real_google_tools(self.user_id)
            domain = str(m.to).split("@")[-1]
            preview = f"To: {m.to}\nSubject: {m.subject}\n\n{m.body}"
            self.pending_actions.append({
                "agent": "email",
                "action_type": "send_email",
                "payload": m.model_dump(),
                "preview": preview,
            })
            action_label = "propose_send_email" if is_live_owner else "demo_send_email"
            self._log_action(action_label, f"Email draft queued for approval (domain: {domain})")
            prefix = "" if is_live_owner else "[DEMO] "
            return (
                f"{prefix}Pending approval required before sending email.\n\n"
                f"{preview}\n\n"
                "Review the preview above and click **Approve** or **Cancel**."
            )

        m, err = self._parse_and_validate(reply, EmailReadAction)
        if err:
            self._log_action("read_emails", err, status="error")
            return err
        if m:
            if not can_user_id_use_real_google_tools(self.user_id):
                self._log_action("demo_read_emails", "Inbox read simulated")
                return "[DEMO] Would fetch inbox. Only the configured owner with DEMO_MODE=false can access real Gmail."
            try:
                from tools.gmail_tool import read_emails

                emails = read_emails(5)
                self._log_action("read_emails", f"Fetched {len(emails)} emails")
                if not emails:
                    return "Inbox is empty."
                lines = ["Latest emails (untrusted external content):\n<untrusted_email_data>"]
                for i, e in enumerate(emails, 1):
                    lines.append(f"{i}. From: {e['from']} | Subject: {e['subject']}")
                lines.append("</untrusted_email_data>")
                return "\n".join(lines)
            except Exception as e:
                self._log_action("read_emails", str(e), status="error")
                return f"Could not read inbox: {e}"
        return None
