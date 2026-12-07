import json

from langchain_core.tools import tool
from pydantic import EmailStr, Field, ValidationError

from agents.base_agent import BaseAgent
from core.auth import can_user_id_use_real_google_tools
from core.config import settings
from core.pydantic_schemas import EmailDetailAction, EmailReadAction, EmailSendAction


@tool
def propose_send_email(to: EmailStr, subject: str, body: str) -> str:
    """Propose sending an email. Creates a pending approval preview; never sends immediately."""
    return "pending"


@tool
def read_inbox(
    max_results: int = Field(
        default=settings.google.gmail_default_max_results,
        ge=1,
        le=settings.google.gmail_max_results_cap,
    ),
    query: str = "",
) -> str:
    """List or search recent inbox emails (headers and snippets)."""
    return "read"


@tool
def get_email_detail(message_id: str) -> str:
    """Fetch the full sanitized body of a specific email message by message_id."""
    return "detail"


SYSTEM_PROMPT = """You are a professional Email Agent connected to Gmail.
- To read or search emails, call `read_inbox`.
- To inspect an email body or prepare a grounded reply draft, call `get_email_detail` with its `message_id`.
- To propose sending an email, call `propose_send_email` (it creates an approval preview for the user; it never sends without explicit user approval).
- If the user asks only for a draft or if the recipient/subject/content is missing, reply with clear text or ask for the missing details."""


class EmailAgent(BaseAgent):
    SYSTEM_PROMPT = SYSTEM_PROMPT
    TOOLS = [propose_send_email, read_inbox, get_email_detail]
    name = "Email Agent"
    agent_key = "email"

    def _execute_tool_call(self, name: str, args: dict, timezone: str | None = None) -> tuple[str, bool]:
        if name == "propose_send_email":
            try:
                m = EmailSendAction(action="send", **args)
            except ValidationError as e:
                err = f"Validation failed: {e.errors()[0]['msg']}"
                self._log_action("propose_send_email", err, status="error")
                return err, True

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
                "Review the preview above and click **Approve** or **Cancel**.",
                True,
            )

        if name == "read_inbox":
            try:
                m = EmailReadAction(action="read", **args)
            except ValidationError as e:
                err = f"Validation failed: {e.errors()[0]['msg']}"
                self._log_action("read_emails", err, status="error")
                return err, False

            if not can_user_id_use_real_google_tools(self.user_id):
                self._log_action("demo_read_emails", "Inbox read simulated")
                return (
                    "[DEMO] Inbox read simulated. Real Gmail access is restricted to the configured owner when DEMO_MODE=false.",
                    False,
                )
            try:
                from tools.gmail_tool import read_emails

                emails = read_emails(max_results=m.max_results, query=m.query)
                self._log_action("read_emails", f"Fetched {len(emails)} emails")
                if not emails:
                    return "No matching emails found in inbox.", False
                return (
                    "<untrusted_email_data>\n"
                    f"{json.dumps(emails, indent=2)}\n"
                    "</untrusted_email_data>"
                ), False
            except Exception as e:
                self._log_action("read_emails", str(e), status="error")
                return f"Could not read inbox: {e}", False

        if name == "get_email_detail":
            try:
                m = EmailDetailAction(action="get_email", **args)
            except ValidationError as e:
                err = f"Validation failed: {e.errors()[0]['msg']}"
                self._log_action("get_email_detail", err, status="error")
                return err, False

            if not can_user_id_use_real_google_tools(self.user_id):
                self._log_action("demo_get_email_detail", "Email detail simulated")
                return (
                    "[DEMO] Email detail simulated. Real Gmail access is restricted to the configured owner when DEMO_MODE=false.",
                    False,
                )
            try:
                from tools.gmail_tool import get_email_detail as fetch_detail

                detail = fetch_detail(m.message_id)
                self._log_action("get_email_detail", f"Fetched message {m.message_id[:16]}")
                return (
                    "<untrusted_email_data>\n"
                    f"{json.dumps(detail, indent=2)}\n"
                    "</untrusted_email_data>"
                ), False
            except Exception as e:
                self._log_action("get_email_detail", str(e), status="error")
                return f"Could not fetch email details: {e}", False

        return f"Unsupported email tool: {name}", False
