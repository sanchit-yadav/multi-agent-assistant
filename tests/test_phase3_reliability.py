import base64
import json
import sys
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, AIMessageChunk


def test_native_tool_calling_works_on_groq_and_gemini_and_feeds_tool_results(monkeypatch):
    from agents.travel_agent import TravelAgent

    agent = TravelAgent()
    tool_msg = AIMessage(
        content="",
        tool_calls=[{"name": "search_place_info", "args": {"query": "Kyoto, Japan"}, "id": "tc-1"}],
    )
    final_msg = AIMessage(content="Kyoto is located at 35.01, 135.76. Recommended 3-day plan...")

    mock_groq_bound = MagicMock()
    mock_groq_bound.invoke.side_effect = RuntimeError("Groq down")
    mock_gemini_bound = MagicMock()
    mock_gemini_bound.invoke.side_effect = [tool_msg, final_msg]

    agent._groq = MagicMock()
    agent._groq.bind_tools.return_value = mock_groq_bound
    agent._gemini = MagicMock()
    agent._gemini.bind_tools.return_value = mock_gemini_bound

    with patch("tools.maps_tool.search_place", return_value={"name": "Kyoto, Japan", "latitude": "35.01", "longitude": "135.76"}):
        reply = agent.chat("Where is Kyoto and plan 3 days?")

    assert "Kyoto is located at 35.01" in reply
    assert agent.last_provider == "gemini"
    # Second call to Gemini must have received a ToolMessage with map data
    second_call_msgs = mock_gemini_bound.invoke.call_args_list[1].args[0]
    assert any(getattr(m, "type", "") == "tool" and "35.01" in str(m.content) for m in second_call_msgs)


def test_streaming_failover_midway_emits_status_and_reset_and_cleans_history():
    from agents.base_agent import BaseAgent

    agent = BaseAgent()

    def broken_mid_stream(msgs):
        yield AIMessageChunk(content="Partial wrong Groq ")
        raise RuntimeError("Groq dropped mid-stream")

    def clean_gemini_stream(msgs):
        yield AIMessageChunk(content="Clean ")
        yield AIMessageChunk(content="Gemini reply")

    mock_groq = MagicMock()
    mock_groq.stream.side_effect = broken_mid_stream
    mock_gemini = MagicMock()
    mock_gemini.stream.side_effect = clean_gemini_stream

    events = []
    with (
        patch.object(agent, "_get_groq_llm", return_value=mock_groq),
        patch.object(agent, "_get_gemini_llm", return_value=mock_gemini),
    ):
        tokens = list(agent.chat_stream("Hello", event_sink=events.append))

    assert "".join(tokens) == "Clean Gemini reply"
    assert any(e.get("type") == "status" and e.get("to") == "gemini" for e in events)
    assert any(e.get("type") == "reset" for e in events)
    assert agent.history[-1]["content"] == "Clean Gemini reply"
    assert "switching to Gemini" not in agent.history[-1]["content"]


def test_streaming_tool_call_failover_discards_partial_tool_and_executes_gemini_tool(monkeypatch):
    from agents.email_agent import EmailAgent
    from core.config import settings

    monkeypatch.setattr(settings, "demo_mode", True)
    agent = EmailAgent()

    def groq_partial_tool_fail(msgs):
        yield AIMessageChunk(
            content="",
            tool_call_chunks=[{"name": "propose_send_email", "args": '{"action": "send", "to": "par', "id": "tc-bad", "index": 0}],
        )
        raise RuntimeError("Groq mid-tool failure")

    def gemini_good_tool(msgs):
        yield AIMessageChunk(
            content="",
            tool_calls=[
                {
                    "name": "propose_send_email",
                    "args": {"to": "alice@example.com", "subject": "Hi", "body": "Body"},
                    "id": "tc-good",
                }
            ],
        )

    mock_groq = MagicMock()
    mock_groq.bind_tools.return_value = mock_groq
    mock_groq.stream.side_effect = groq_partial_tool_fail
    mock_gemini = MagicMock()
    mock_gemini.bind_tools.return_value = mock_gemini
    mock_gemini.stream.side_effect = gemini_good_tool

    events = []
    with (
        patch.object(agent, "_get_groq_llm", return_value=mock_groq),
        patch.object(agent, "_get_gemini_llm", return_value=mock_gemini),
    ):
        output = "".join(agent.chat_stream("Email alice@example.com", event_sink=events.append))

    assert "Pending approval" in output
    assert len(agent.pending_actions) == 1
    assert agent.pending_actions[0]["payload"]["to"] == "alice@example.com"
    assert "{" not in output  # Raw tool JSON never leaked
    assert any(e.get("type") == "reset" for e in events)


def test_streaming_dual_failure_does_not_save_failure_as_assistant_reply():
    from agents.base_agent import BaseAgent

    agent = BaseAgent()
    mock_groq = MagicMock()
    mock_groq.stream.side_effect = RuntimeError("Groq down")
    mock_gemini = MagicMock()
    mock_gemini.stream.side_effect = RuntimeError("Gemini down")

    with (
        patch.object(agent, "_get_groq_llm", return_value=mock_groq),
        patch.object(agent, "_get_gemini_llm", return_value=mock_gemini),
    ):
        with pytest.raises(RuntimeError):
            list(agent.chat_stream("Hello"))

    assert not any(m["role"] == "assistant" for m in agent.history)


@pytest.mark.asyncio
async def test_single_orchestration_path_and_no_duplicate_user_messages(monkeypatch):
    from core import orchestrator

    monkeypatch.setattr(orchestrator, "_graph", None)
    monkeypatch.setattr(orchestrator, "load_hot_memory", AsyncMock(return_value=[]))
    monkeypatch.setattr(orchestrator, "save_hot_memory", AsyncMock())
    monkeypatch.setattr(orchestrator, "load_recent_messages", AsyncMock(return_value=[]))
    monkeypatch.setattr(orchestrator, "search_memory", AsyncMock(return_value=[]))

    mock_router = MagicMock()
    mock_router.invoke.return_value = MagicMock(
        content=json.dumps({
            "agent": "travel",
            "reason": "Travel query",
            "collaborate": False,
            "next_agent": None,
        })
    )

    class FakeTravel:
        agent_key = "travel"
        last_provider = "groq"
        history = []
        actions = []
        errors = []
        pending_actions = []
        needs_input = False

        def chat(self, prompt, semantic_context="", event_sink=None, timezone=None):
            if event_sink:
                event_sink({"type": "token", "token": "Goa plan"})
            return "Goa plan"

    graph = orchestrator.get_graph()
    orig_ainvoke = graph.ainvoke
    call_count = 0

    async def spy_ainvoke(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        return await orig_ainvoke(*args, **kwargs)

    with (
        patch.object(orchestrator, "_router_llm", mock_router),
        patch.object(orchestrator, "_get_agent_registry", return_value={"travel": (FakeTravel, "Travel Agent")}),
        patch.object(graph, "ainvoke", side_effect=spy_ainvoke),
    ):
        sync_state = await orchestrator.run_graph("Plan Goa", session_id="s1", agent_mode="auto", user_id="u1")
        stream_events = [ev async for ev in orchestrator.stream_graph("Plan Goa", session_id="s1", agent_mode="auto", user_id="u1")]

    # Both sync and stream MUST use the exact same LangGraph graph
    assert call_count == 2
    # Must NOT duplicate user message 4 times
    assert len(sync_state["messages"]) == 1
    assert any(ev["type"] == "token" and ev["token"] == "Goa plan" for ev in stream_events)


@pytest.mark.asyncio
async def test_step2_skipped_when_step1_waiting_for_approval(monkeypatch):
    from core import orchestrator

    monkeypatch.setattr(orchestrator, "_graph", None)
    monkeypatch.setattr(orchestrator, "load_hot_memory", AsyncMock(return_value=[]))
    monkeypatch.setattr(orchestrator, "save_hot_memory", AsyncMock())
    monkeypatch.setattr(orchestrator, "load_recent_messages", AsyncMock(return_value=[]))
    monkeypatch.setattr(orchestrator, "search_memory", AsyncMock(return_value=[]))

    mock_router = MagicMock()
    mock_router.invoke.return_value = MagicMock(
        content=json.dumps({
            "agent": "email",
            "reason": "Send then calendar",
            "collaborate": True,
            "next_agent": "calendar",
        })
    )

    step2_called = False

    class FakeEmail:
        agent_key = "email"
        last_provider = "groq"
        history = []
        actions = []
        errors = []
        pending_actions = [{"agent": "email", "action_type": "send_email", "payload": {}, "preview": "p"}]
        needs_input = False

        def chat(self, prompt, semantic_context="", event_sink=None, timezone=None):
            return "Pending approval required."

    class FakeCal:
        agent_key = "calendar"
        last_provider = "groq"
        history = []
        actions = []
        errors = []
        pending_actions = []
        needs_input = False

        def chat(self, prompt, semantic_context="", event_sink=None, timezone=None):
            nonlocal step2_called
            step2_called = True
            return "Step 2"

    with (
        patch.object(orchestrator, "_router_llm", mock_router),
        patch.object(
            orchestrator,
            "_get_agent_registry",
            return_value={"email": (FakeEmail, "Email Agent"), "calendar": (FakeCal, "Calendar Agent")},
        ),
    ):
        state = await orchestrator.run_graph("Send email and add event", session_id="skip-2", agent_mode="auto", user_id="u1")

    assert step2_called is False
    assert state["step2_agent"] is None


@pytest.mark.asyncio
async def test_research_as_step2_builds_short_query_not_full_handoff(monkeypatch):
    from core import orchestrator

    monkeypatch.setattr(orchestrator, "_graph", None)
    monkeypatch.setattr(orchestrator, "load_hot_memory", AsyncMock(return_value=[]))
    monkeypatch.setattr(orchestrator, "save_hot_memory", AsyncMock())
    monkeypatch.setattr(orchestrator, "load_recent_messages", AsyncMock(return_value=[]))
    monkeypatch.setattr(orchestrator, "search_memory", AsyncMock(return_value=[]))

    mock_router = MagicMock()
    mock_router.invoke.return_value = MagicMock(
        content=json.dumps({
            "agent": "travel",
            "reason": "Travel then research",
            "collaborate": True,
            "next_agent": "research",
        })
    )

    long_step1 = "Kyoto itinerary " + ("details " * 80)

    class FakeTravel:
        agent_key = "travel"
        last_provider = "groq"
        history = []
        actions = []
        errors = []
        pending_actions = []
        needs_input = False

        def chat(self, prompt, semantic_context="", event_sink=None, timezone=None):
            return long_step1

    from agents.research_agent import ResearchAgent

    captured_queries = []

    def fake_search_status(q, max_results=5):
        captured_queries.append(q)
        return {
            "ok": True,
            "provider": "tavily",
            "results": [{"title": "Kyoto Visa", "url": "https://gov.example/visa", "content": "Visa free for 90 days."}],
            "error": "",
        }

    with (
        patch.object(orchestrator, "_router_llm", mock_router),
        patch.object(
            orchestrator,
            "_get_agent_registry",
            return_value={"travel": (FakeTravel, "Travel Agent"), "research": (ResearchAgent, "Research Agent")},
        ),
        patch("tools.search_tool.search_with_status", side_effect=fake_search_status),
        patch.object(ResearchAgent, "_call_llm", return_value=("Check https://gov.example/visa", "groq")),
    ):
        await orchestrator.run_graph("Plan Kyoto trip and check Japan visa rules", session_id="collab-q", agent_mode="auto", user_id="u1")

    assert len(captured_queries) == 1
    assert len(captured_queries[0]) <= 120
    assert "details details" not in captured_queries[0]


def test_calendar_timezone_tomorrow_midnight_and_month_end(monkeypatch):
    from core.config import settings
    from tools import calendar_tool

    assert settings.default_timezone == "Asia/Kolkata"

    inserted_bodies = []

    class FakeEvents:
        def insert(self, calendarId, body):
            inserted_bodies.append(body)
            return MagicMock(execute=lambda: {"htmlLink": "https://cal.example/ev1"})

    with patch("tools.calendar_tool._service", return_value=MagicMock(events=lambda: FakeEvents())):
        # 1. Tomorrow at month end (2026-01-31 -> 2026-02-01) and midnight rollover (23:30 + 2h -> 01:30 next day)
        calendar_tool.create_event("Month-End Midnight", "2026-01-31", "23:30", duration_hours=2, timezone="America/New_York")

    body = inserted_bodies[0]
    assert body["start"]["timeZone"] == "America/New_York"
    assert body["end"]["timeZone"] == "America/New_York"
    assert body["start"]["dateTime"].startswith("2026-01-31T23:30:00-05:00")
    assert body["end"]["dateTime"].startswith("2026-02-01T01:30:00-05:00")


def test_calendar_agent_injects_current_datetime_and_timezone():
    from agents.calendar_agent import CalendarAgent

    agent = CalendarAgent()
    msgs = agent._build_messages(extra="Schedule tomorrow at 9am", timezone="Europe/London")
    sys_text = str(msgs[0].content)
    assert "Europe/London" in sys_text
    assert str(datetime.now(UTC).year) in sys_text


def test_google_auth_no_streamlit_no_browser_in_server_and_minimal_scopes(tmp_path, monkeypatch):
    # Ensure auth.google_auth does NOT import streamlit
    sys.modules.pop("streamlit", None)
    import importlib

    from auth import google_auth

    importlib.reload(google_auth)
    assert "streamlit" not in sys.modules

    # Missing token must raise GoogleAuthError instead of launching local browser server
    monkeypatch.setattr(google_auth, "TOKEN_PATH", str(tmp_path / "missing_token.json"))
    monkeypatch.setattr(google_auth, "CREDS_PATH", str(tmp_path / "missing_creds.json"))
    monkeypatch.delenv("GOOGLE_TOKEN_JSON", raising=False)

    with pytest.raises(google_auth.GoogleAuthError):
        google_auth.get_google_credentials(scopes=google_auth.GMAIL_READ_SCOPES)

    # Corrupt token JSON must raise clear GoogleAuthError
    bad_tok = tmp_path / "bad_token.json"
    bad_tok.write_text("{not-json", encoding="utf-8")
    monkeypatch.setattr(google_auth, "TOKEN_PATH", str(bad_tok))
    with pytest.raises(google_auth.GoogleAuthError):
        google_auth.get_google_credentials(scopes=google_auth.GMAIL_SEND_SCOPES)

    assert google_auth.GMAIL_SEND_SCOPES == ["https://www.googleapis.com/auth/gmail.send"]
    assert google_auth.GMAIL_READ_SCOPES == ["https://www.googleapis.com/auth/gmail.readonly"]
    assert google_auth.CALENDAR_SCOPES == ["https://www.googleapis.com/auth/calendar.events"]


def test_gmail_body_search_and_html_sanitization():
    from tools import gmail_tool

    html_payload = "<html><head><script>alert(1)</script><style>body{}</style></head><body><p>Hello <b>World</b></p></body></html>"
    encoded = base64.urlsafe_b64encode(html_payload.encode("utf-8")).decode("ascii")

    mock_svc = MagicMock()
    mock_svc.users.return_value.messages.return_value.list.return_value.execute.return_value = {"messages": [{"id": "m1"}]}
    mock_svc.users.return_value.messages.return_value.get.return_value.execute.return_value = {
        "id": "m1",
        "snippet": "Hello World",
        "payload": {
            "headers": [{"name": "From", "value": "boss@co.com"}, {"name": "Subject", "value": "Report"}, {"name": "Date", "value": "Mon"}],
            "mimeType": "text/html",
            "body": {"data": encoded},
        },
    }

    with patch("tools.gmail_tool._service", return_value=mock_svc):
        emails = gmail_tool.read_emails(max_results=5, query="Report")
        detail = gmail_tool.get_email_detail("m1")

    assert mock_svc.users.return_value.messages.return_value.list.call_args.kwargs["q"] == "Report"
    assert len(emails) == 1
    assert "alert(1)" not in detail["body"]
    assert "<script>" not in detail["body"]
    assert "Hello World" in detail["body"]


def test_research_cites_only_returned_urls_and_reports_search_failure():
    from agents.research_agent import ResearchAgent

    agent = ResearchAgent()
    with (
        patch("tools.search_tool.search_with_status", return_value={"ok": False, "results": [], "error": "Tavily 503"}),
        patch.object(agent, "_call_llm", return_value=("Here is info from https://hallucinated.evil/fake", "groq")),
    ):
        reply = agent.chat("Latest AI regulation news")

    assert "search" in reply.lower() and ("unavailable" in reply.lower() or "failed" in reply.lower())
    assert "https://hallucinated.evil/fake" not in reply


def test_maps_checks_http_status_and_caches_requests():
    import requests as req_lib

    from tools import maps_tool

    maps_tool.clear_maps_cache()
    resp_err = MagicMock()
    resp_err.raise_for_status.side_effect = req_lib.HTTPError("429 Too Many Requests")
    with patch("tools.maps_tool.requests.get", return_value=resp_err):
        res = maps_tool.search_place("Tokyo")
    assert "error" in res

    resp_ok = MagicMock()
    resp_ok.raise_for_status.return_value = None
    resp_ok.json.return_value = [{"display_name": "Tokyo, Japan", "lat": "35.68", "lon": "139.76"}]
    with patch("tools.maps_tool.requests.get", return_value=resp_ok) as mock_get:
        r1 = maps_tool.search_place("Tokyo")
        r2 = maps_tool.search_place("Tokyo")
    assert r1 == r2
    assert mock_get.call_count == 1  # Served second call from cache
    assert "github.com" in maps_tool.HEADERS["User-Agent"] or "contact" in maps_tool.HEADERS["User-Agent"].lower()


def test_api_returns_500_when_graph_raises_on_dual_router_failure(monkeypatch):
    from api.main import app
    from core import orchestrator
    from core.config import settings

    monkeypatch.setattr(settings, "user_tokens", json.dumps({"tok-u": "u1"}))
    headers = {"Authorization": "Bearer tok-u"}

    mock_groq = MagicMock()
    mock_groq.invoke.side_effect = RuntimeError("Groq down")
    mock_gemini = MagicMock()
    mock_gemini.invoke.side_effect = RuntimeError("Gemini down")

    with (
        patch("db.qdrant_client.ensure_collection", new=AsyncMock()),
        patch("api.main.get_rate_limit_count", new=AsyncMock(return_value=0)),
        patch("api.main.increment_rate_limit", new=AsyncMock(return_value=1)),
        patch.object(orchestrator, "_router_llm", mock_groq),
        patch.object(orchestrator, "_router_gemini_llm", mock_gemini),
    ):
        with TestClient(app) as client:
            r = client.post("/chat", json={"message": "Hello", "session_id": "s1"}, headers=headers)
    assert r.status_code == 500
