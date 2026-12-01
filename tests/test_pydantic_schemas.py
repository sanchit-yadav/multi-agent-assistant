import pytest
from pydantic import ValidationError
from core.pydantic_schemas import (
    RoutingDecision,
    EmailSendAction,
    CalendarCreateAction,
    CalendarListAction,
    TravelSearchPlace,
    ChatRequest,
)


# ── RoutingDecision ───────────────────────────────────────────────────────────

def test_valid_routing_decision():
    d = RoutingDecision(agent="email", reason="user wants to send email")
    assert d.agent == "email"
    assert d.collaborate is False
    assert d.next_agent is None


def test_routing_collaboration_fields():
    d = RoutingDecision(
        agent="research", reason="research first",
        collaborate=True, next_agent="calendar"
    )
    assert d.collaborate is True
    assert d.next_agent == "calendar"


def test_invalid_agent_name_rejected():
    with pytest.raises(ValidationError):
        RoutingDecision(agent="finance", reason="test")


# ── EmailSendAction ───────────────────────────────────────────────────────────

def test_valid_email_send_action():
    action = EmailSendAction(
        action="send",
        to="test@example.com",
        subject="Hello",
        body="Test body"
    )
    assert action.to == "test@example.com"


def test_invalid_email_address_rejected():
    with pytest.raises(ValidationError):
        EmailSendAction(action="send", to="not-an-email", subject="Test", body="Body")


def test_empty_subject_rejected():
    with pytest.raises(ValidationError):
        EmailSendAction(action="send", to="test@example.com", subject="   ", body="Body")


def test_empty_body_rejected():
    with pytest.raises(ValidationError):
        EmailSendAction(action="send", to="test@example.com", subject="Subj", body="  ")


# ── CalendarCreateAction ──────────────────────────────────────────────────────

def test_valid_calendar_create():
    action = CalendarCreateAction(
        action="create", title="Team meeting",
        date="2025-07-01", time="14:00", duration_hours=2
    )
    assert action.title == "Team meeting"
    assert action.duration_hours == 2


def test_invalid_date_format_rejected():
    with pytest.raises(ValidationError):
        CalendarCreateAction(
            action="create", title="Test",
            date="01/07/2025", time="14:00"
        )


def test_invalid_time_format_rejected():
    with pytest.raises(ValidationError):
        CalendarCreateAction(
            action="create", title="Test",
            date="2025-07-01", time="2:30 PM"
        )


def test_invalid_duration_rejected():
    with pytest.raises(ValidationError):
        CalendarCreateAction(
            action="create", title="Test",
            date="2025-07-01", time="14:00", duration_hours=30
        )


# ── CalendarListAction ────────────────────────────────────────────────────────

def test_valid_calendar_list():
    action = CalendarListAction(action="list", days_ahead=14)
    assert action.days_ahead == 14


def test_calendar_list_default_days():
    action = CalendarListAction(action="list")
    assert action.days_ahead == 7


def test_calendar_list_invalid_days():
    with pytest.raises(ValidationError):
        CalendarListAction(action="list", days_ahead=200)


# ── TravelSearchPlace ─────────────────────────────────────────────────────────

def test_valid_travel_search():
    action = TravelSearchPlace(action="search_place", query="Jaipur, India")
    assert action.query == "Jaipur, India"


def test_empty_travel_query_rejected():
    with pytest.raises(ValidationError):
        TravelSearchPlace(action="search_place", query="  ")


# ── ChatRequest ───────────────────────────────────────────────────────────────

def test_valid_chat_request():
    req = ChatRequest(message="Plan a trip to Goa", agent_mode="auto")
    assert req.message == "Plan a trip to Goa"


def test_empty_chat_message_rejected():
    with pytest.raises(ValidationError):
        ChatRequest(message="  ")


def test_oversized_chat_message_rejected():
    with pytest.raises(ValidationError):
        ChatRequest(message="x" * 5000)


def test_invalid_agent_mode_rejected():
    with pytest.raises(ValidationError):
        ChatRequest(message="Hello", agent_mode="finance")
