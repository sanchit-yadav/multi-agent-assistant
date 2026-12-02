import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_run_graph_routes_single_agent_end_to_end(monkeypatch):
    from core import orchestrator

    monkeypatch.setattr(orchestrator, "_graph", None)
    monkeypatch.setattr(orchestrator, "load_hot_memory", AsyncMock(return_value=[]))
    monkeypatch.setattr(orchestrator, "save_hot_memory", AsyncMock())
    monkeypatch.setattr(orchestrator, "load_recent_messages", AsyncMock(return_value=[]))
    monkeypatch.setattr(orchestrator, "search_memory", AsyncMock(return_value=["User prefers concise bullet points."]))

    mock_router = MagicMock()
    mock_router.invoke.return_value = MagicMock(
        content=json.dumps({
            "agent": "travel",
            "reason": "User asked for trip itinerary",
            "collaborate": False,
            "next_agent": None,
        })
    )

    class FakeTravel:
        agent_key = "travel"
        last_provider = "groq"
        history = []
        actions = [{"agent": "travel", "action": "search_place", "detail": "Kyoto", "status": "success"}]
        errors = []

        def chat(self, prompt, semantic_context=""):
            assert "User prefers concise bullet points." in semantic_context
            self.history.append({"role": "user", "content": prompt})
            self.history.append({"role": "assistant", "content": "3-day Kyoto plan"})
            return "3-day Kyoto plan"

    with (
        patch.object(orchestrator, "_router_llm", mock_router),
        patch("agents.travel_agent.TravelAgent", FakeTravel),
    ):
        state = await orchestrator.run_graph("Plan 3 days in Kyoto", session_id="orch-1", agent_mode="auto")

    assert state["current_agent"] == "travel"
    assert state["step1_agent"] == "Travel Agent"
    assert state["step1_reply"] == "3-day Kyoto plan"
    assert state["step2_agent"] is None
    assert state["agent_output"] == "3-day Kyoto plan"
    assert state["actions"][0]["detail"] == "Kyoto"


@pytest.mark.asyncio
async def test_run_graph_collaborative_handoff_passes_step1_context(monkeypatch):
    from core import orchestrator

    monkeypatch.setattr(orchestrator, "_graph", None)
    monkeypatch.setattr(orchestrator, "load_hot_memory", AsyncMock(return_value=[]))
    monkeypatch.setattr(orchestrator, "save_hot_memory", AsyncMock())
    monkeypatch.setattr(orchestrator, "load_recent_messages", AsyncMock(return_value=[]))
    monkeypatch.setattr(orchestrator, "search_memory", AsyncMock(return_value=[]))

    mock_router = MagicMock()
    mock_router.invoke.return_value = MagicMock(
        content=json.dumps({
            "agent": "research",
            "reason": "Research topic first then email summary",
            "collaborate": True,
            "next_agent": "email",
        })
    )

    class FakeResearch:
        agent_key = "research"
        last_provider = "gemini"
        history = []
        actions = [{"agent": "research", "action": "web_search", "detail": "AI news", "status": "success"}]
        errors = [{"agent": "research", "provider": "groq", "error": "429", "fallback": "gemini", "resolved": True}]

        def chat(self, prompt, semantic_context=""):
            return "Latest AI trends summary"

    class FakeEmail:
        agent_key = "email"
        last_provider = "groq"
        history = []
        actions = [{"agent": "email", "action": "demo_send_email", "detail": "To: team@co.com", "status": "success"}]
        errors = []

        def chat(self, prompt, semantic_context=""):
            assert "Latest AI trends summary" in prompt
            return "[DEMO] Sent summary to team@co.com"

    fake_registry = {
        "research": (FakeResearch, "Research Agent"),
        "email": (FakeEmail, "Email Agent"),
    }

    with (
        patch.object(orchestrator, "_router_llm", mock_router),
        patch("agents.research_agent.ResearchAgent", FakeResearch),
        patch.object(orchestrator, "_get_agent_registry", return_value=fake_registry),
    ):
        state = await orchestrator.run_graph("Research AI news and email team@co.com", session_id="orch-2", agent_mode="auto")

    assert state["step1_agent"] == "Research Agent"
    assert state["step1_reply"] == "Latest AI trends summary"
    assert state["step2_agent"] == "Email Agent"
    assert state["step2_reply"] == "[DEMO] Sent summary to team@co.com"
    assert state["agent_output"] == "[DEMO] Sent summary to team@co.com"
    assert len(state["actions"]) == 2
    assert len(state["errors"]) == 1


def test_router_prevents_self_collaboration():
    from core.orchestrator import router_node

    mock_router = MagicMock()
    mock_router.invoke.return_value = MagicMock(
        content=json.dumps({
            "agent": "email",
            "reason": "Email only",
            "collaborate": True,
            "next_agent": "email",
        })
    )
    with patch("core.orchestrator._router_llm", mock_router):
        result = router_node({"user_input": "Send an email", "agent_mode": "collaborate", "errors": []})

    assert result["current_agent"] == "email"
    assert result["collaborate"] is False
    assert result["next_agent"] is None


@pytest.mark.asyncio
async def test_run_graph_handles_unexpected_graph_exception(monkeypatch):
    from core import orchestrator

    fake_graph = MagicMock()
    fake_graph.ainvoke = AsyncMock(side_effect=RuntimeError("graph crash"))
    monkeypatch.setattr(orchestrator, "get_graph", lambda: fake_graph)

    state = await orchestrator.run_graph("Hello", session_id="err-1")
    assert "Request processing failed" in state["agent_output"]
    assert state["error"] == "graph crash"
