import asyncio
import base64
from unittest.mock import MagicMock, patch


def test_calendar_agent_live_and_demo_paths(monkeypatch):
    from agents.calendar_agent import CalendarAgent
    from core.config import settings

    # Live owner: propose_create_event + list_upcoming_events (success, empty, error) + validation
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "owner_user_id", "owner-1")

    agent = CalendarAgent()
    agent.user_id = "owner-1"

    bad_out, stop_bad = agent._execute_tool_call(
        "propose_create_event", {"title": "   ", "date": "2026-12-03", "time": "09:00"}
    )
    assert "Validation failed" in bad_out
    assert stop_bad is True

    ok_out, stop_ok = agent._execute_tool_call(
        "propose_create_event",
        {"title": "Standup", "date": "2026-12-03", "time": "09:30", "timezone": "UTC"},
    )
    assert stop_ok is True
    assert not ok_out.startswith("[DEMO]")
    assert len(agent.pending_actions) == 1
    assert agent.pending_actions[0]["action_type"] == "create_event"

    # list_upcoming_events paths
    bad_list, _ = agent._execute_tool_call("list_upcoming_events", {"days_ahead": 999})
    assert "Validation failed" in bad_list

    with patch("tools.calendar_tool.list_events", return_value=[{"summary": "Sync", "start": "2026-12-03T10:00:00Z"}]):
        listed, stop_list = agent._execute_tool_call("list_upcoming_events", {"days_ahead": 5})
    assert stop_list is False
    assert "<untrusted_calendar_data>" in listed
    assert "Sync" in listed

    with patch("tools.calendar_tool.list_events", return_value=[]):
        empty_list, _ = agent._execute_tool_call("list_upcoming_events", {"days_ahead": 5})
    assert "No events" in empty_list

    with patch("tools.calendar_tool.list_events", side_effect=RuntimeError("Cal API 503")):
        err_list, _ = agent._execute_tool_call("list_upcoming_events", {"days_ahead": 5})
    assert "Could not fetch events" in err_list

    # Demo user list_upcoming_events (allows follow-up tool calls in multi-step turn)
    monkeypatch.setattr(settings, "demo_mode", True)
    demo_list, stop_demo = agent._execute_tool_call("list_upcoming_events", {"days_ahead": 7})
    assert stop_demo is False
    assert "[DEMO]" in demo_list

    # Unsupported tool
    unsup, _ = agent._execute_tool_call("unknown_tool", {})
    assert "Unsupported" in unsup


def test_email_agent_all_tool_paths_and_failures(monkeypatch):
    from agents.email_agent import EmailAgent
    from core.config import settings

    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "owner_user_id", "owner-1")

    agent = EmailAgent()
    agent.user_id = "owner-1"

    bad_send, _ = agent._execute_tool_call("propose_send_email", {"to": "not-an-email", "subject": "Hi", "body": "B"})
    assert "Validation failed" in bad_send

    ok_send, stop_send = agent._execute_tool_call(
        "propose_send_email", {"to": "alice@example.com", "subject": "Report", "body": "Ready"}
    )
    assert stop_send is True
    assert not ok_send.startswith("[DEMO]")
    assert len(agent.pending_actions) == 1

    # read_inbox success, empty, error, validation
    bad_read, _ = agent._execute_tool_call("read_inbox", {"max_results": 0})
    assert "Validation failed" in bad_read

    with patch("tools.gmail_tool.read_emails", return_value=[{"id": "m1", "from": "bob@example.com", "subject": "Hi"}]):
        inbox_out, _ = agent._execute_tool_call("read_inbox", {"max_results": 3, "query": "from:bob"})
    assert "<untrusted_email_data>" in inbox_out
    assert "m1" in inbox_out

    with patch("tools.gmail_tool.read_emails", return_value=[]):
        empty_inbox, _ = agent._execute_tool_call("read_inbox", {"max_results": 3})
    assert "No matching emails" in empty_inbox

    with patch("tools.gmail_tool.read_emails", side_effect=RuntimeError("Gmail down")):
        err_inbox, _ = agent._execute_tool_call("read_inbox", {"max_results": 3})
    assert "Could not read inbox" in err_inbox

    # get_email_detail validation, success, error
    bad_detail, _ = agent._execute_tool_call("get_email_detail", {"message_id": ""})
    assert "Validation failed" in bad_detail

    with patch("tools.gmail_tool.get_email_detail", return_value={"id": "m1", "body": "Hello body"}):
        detail_out, _ = agent._execute_tool_call("get_email_detail", {"message_id": "m1"})
    assert "<untrusted_email_data>" in detail_out
    assert "Hello body" in detail_out

    with patch("tools.gmail_tool.get_email_detail", side_effect=RuntimeError("404")):
        err_detail, _ = agent._execute_tool_call("get_email_detail", {"message_id": "m1"})
    assert "Could not fetch email details" in err_detail

    # Non-owner blocked from real reads in demo mode
    monkeypatch.setattr(settings, "demo_mode", True)
    demo_read, _ = agent._execute_tool_call("read_inbox", {"max_results": 2})
    demo_det, _ = agent._execute_tool_call("get_email_detail", {"message_id": "m1"})
    assert "[DEMO]" in demo_read
    assert "[DEMO]" in demo_det

    unsup, _ = agent._execute_tool_call("other", {})
    assert "Unsupported" in unsup


def test_travel_agent_all_tool_paths_and_failures():
    from agents.travel_agent import TravelAgent

    agent = TravelAgent()

    bad_place, _ = agent._execute_tool_call("search_place_info", {"query": "   "})
    assert "Validation failed" in bad_place

    with patch("tools.maps_tool.search_place", return_value={"name": "Kyoto", "latitude": "35.0", "longitude": "135.7"}):
        ok_place, _ = agent._execute_tool_call("search_place_info", {"query": "Kyoto"})
    assert "<untrusted_map_data>" in ok_place
    assert "Kyoto" in ok_place

    with patch("tools.maps_tool.search_place", return_value={"error": "No location found"}):
        no_place, _ = agent._execute_tool_call("search_place_info", {"query": "NowhereXYZ"})
    assert "No location found" in no_place

    with patch("tools.maps_tool.search_place", side_effect=RuntimeError("Timeout")):
        exc_place, _ = agent._execute_tool_call("search_place_info", {"query": "Paris"})
    assert "Map lookup failed" in exc_place

    bad_near, _ = agent._execute_tool_call("find_nearby_places", {"lat": 120.0, "lon": 10.0, "category": "tourism"})
    assert "Validation failed" in bad_near

    with patch("tools.maps_tool.get_nearby_places", return_value=[{"name": "Fushimi Inari", "type": "attraction"}]):
        ok_near, _ = agent._execute_tool_call("find_nearby_places", {"lat": 35.0, "lon": 135.7, "category": "tourism"})
    assert "Fushimi Inari" in ok_near

    with patch("tools.maps_tool.get_nearby_places", return_value=[]):
        empty_near, _ = agent._execute_tool_call("find_nearby_places", {"lat": 35.0, "lon": 135.7, "category": "tourism"})
    assert "No nearby places" in empty_near

    with patch("tools.maps_tool.get_nearby_places", side_effect=RuntimeError("Overpass 504")):
        exc_near, _ = agent._execute_tool_call("find_nearby_places", {"lat": 35.0, "lon": 135.7, "category": "tourism"})
    assert "Nearby search failed" in exc_near

    unsup, _ = agent._execute_tool_call("unknown", {})
    assert "Unsupported" in unsup


def test_search_tool_tavily_duckduckgo_and_dual_failure(monkeypatch):
    from core.config import settings
    from tools import search_tool

    search_tool._tavily_cache = None
    monkeypatch.setattr(settings, "tavily_api_key", "tvly-test")

    mock_tavily = MagicMock()
    mock_tavily.search.return_value = {"results": [{"title": "T1", "url": "https://t.example", "content": "C1"}]}
    with patch("tavily.TavilyClient", return_value=mock_tavily):
        res = search_tool.search_with_status("python 3.13", max_results=2)
    assert res["ok"] is True
    assert res["provider"] == "tavily"
    assert res["results"][0]["url"] == "https://t.example"

    # Tavily fails -> DuckDuckGo succeeds
    search_tool._tavily_cache = None
    mock_ddgs_ctx = MagicMock()
    mock_ddgs_ctx.text.return_value = [{"title": "D1", "href": "https://d.example", "body": "Duck"}]
    mock_ddgs_cls = MagicMock()
    mock_ddgs_cls.return_value.__enter__.return_value = mock_ddgs_ctx

    with (
        patch("tavily.TavilyClient", side_effect=RuntimeError("Tavily 401")),
        patch("duckduckgo_search.DDGS", mock_ddgs_cls),
    ):
        ddg_res = search_tool.search_with_status("python 3.13")
        plain = search_tool.search("python 3.13")
    assert ddg_res["ok"] is True
    assert ddg_res["provider"] == "duckduckgo"
    assert plain[0]["url"] == "https://d.example"

    # Dual failure
    search_tool._tavily_cache = None
    with (
        patch("tavily.TavilyClient", side_effect=RuntimeError("Tavily down")),
        patch("duckduckgo_search.DDGS", side_effect=RuntimeError("DDG blocked")),
    ):
        fail_res = search_tool.search_with_status("python 3.13")
    assert fail_res["ok"] is False
    assert fail_res["provider"] == "none"
    assert "Tavily down" in fail_res["error"] and "DDG blocked" in fail_res["error"]


def test_gmail_and_calendar_tool_success_and_error_paths():
    from tools import calendar_tool, gmail_tool

    svc = MagicMock()
    svc.users().messages().send().execute.return_value = {"id": "sent-99"}
    svc.users().messages().list().execute.return_value = {"messages": [{"id": "m-1"}]}
    svc.users().messages().get().execute.side_effect = [
        {"snippet": "Snip", "payload": {"headers": [{"name": "From", "value": "a@b.com"}, {"name": "Subject", "value": "Hi"}]}},
        {
            "snippet": "Snip",
            "payload": {
                "headers": [{"name": "From", "value": "a@b.com"}, {"name": "Subject", "value": "Hi"}],
                "parts": [
                    {
                        "mimeType": "text/html",
                        "body": {"data": base64.urlsafe_b64encode(b"<p>HTML Body</p><script>alert(1)</script>").decode()},
                    }
                ],
            },
        },
    ]

    with patch.object(gmail_tool, "_service", return_value=svc):
        sent = gmail_tool.send_email("bob@example.com", "Subj", "Hello")
        assert "bob@example.com" in sent and "Subj" in sent
        rows = gmail_tool.read_emails(max_results=2, query="Hi")
        assert rows[0]["id"] == "m-1"
        detail = gmail_tool.get_email_detail("m-1")
        assert "HTML Body" in detail["body"]
        assert "alert" not in detail["body"]

    cal_svc = MagicMock()
    cal_svc.events().insert().execute.return_value = {"htmlLink": "https://cal.example/1"}
    cal_svc.events().list().execute.return_value = {
        "items": [{"summary": "Retro", "start": {"dateTime": "2026-12-03T15:00:00+00:00"}}]
    }
    with patch.object(calendar_tool, "_service", return_value=cal_svc):
        created = calendar_tool.create_event("Retro", "2026-12-03", "15:00", timezone="UTC")
        assert "https://cal.example/1" in created
        listed = calendar_tool.list_events(days_ahead=3, timezone="UTC")
        assert listed[0]["title"] == "Retro"


def test_qdrant_transient_retry_and_failure_handling():
    from db import qdrant_client

    qdrant_client.reset_qdrant_clients()
    mock_client = MagicMock()
    mock_client.upsert.side_effect = [TimeoutError("transient"), None]
    mock_client.query_points.side_effect = [ConnectionError("transient"), TimeoutError("still down")]
    mock_client.delete.side_effect = RuntimeError("delete err")

    # Make async methods return coroutines
    upsert_calls = 0

    async def fake_upsert(**kwargs):
        nonlocal upsert_calls
        upsert_calls += 1
        if upsert_calls == 1:
            raise TimeoutError("transient")

    async def fake_query(**kwargs):
        raise ConnectionError("down")

    async def fake_delete(**kwargs):
        raise RuntimeError("delete err")

    mock_client.upsert = fake_upsert
    mock_client.query_points = fake_query
    mock_client.delete = fake_delete

    async def _run():
        with (
            patch.object(qdrant_client, "get_qdrant", return_value=mock_client),
            patch.object(qdrant_client, "_embed_text", return_value=[0.1] * 4),
        ):
            await qdrant_client.store_memory("u1", "research", "s1", "Remember this")
            assert upsert_calls == 2

            res = await qdrant_client.search_memory("u1", "research", "Remember")
            assert res == []

            ok, err = await qdrant_client.delete_user_vectors("u1", session_id="s1")
            assert ok is False
            assert "delete err" in err

        indexed_fields: list[str] = []

        async def fake_get_collection(name):
            return {"name": name}

        async def fake_create_payload_index(**kwargs):
            indexed_fields.append(kwargs["field_name"])

        mock_client.get_collection = fake_get_collection
        mock_client.create_payload_index = fake_create_payload_index
        with patch.object(qdrant_client, "get_qdrant", return_value=mock_client):
            await qdrant_client.ensure_collection()
        assert indexed_fields == ["user_id", "agent", "session_id"]

    asyncio.run(_run())
    qdrant_client.reset_qdrant_clients()
