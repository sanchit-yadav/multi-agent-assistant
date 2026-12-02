import math
import os
from unittest.mock import MagicMock, patch

import pytest


def _unit_vec(index: int, size: int = 768) -> list[float]:
    vec = [0.0] * size
    vec[index] = 1.0
    return vec


def _near_vec(index: int, noise: float = 0.1, size: int = 768) -> list[float]:
    vec = [0.0] * size
    vec[index] = 1.0
    vec[(index + 1) % size] = noise
    norm = math.sqrt(sum(x * x for x in vec))
    return [x / norm for x in vec]


def test_phase1_model_and_qdrant_settings_updated():
    from core.config import settings

    assert settings.groq_model == "openai/gpt-oss-120b"
    assert settings.gemini_model == "gemini-3.5-flash-lite"
    assert settings.gemini_embedding_model == "gemini-embedding-2"
    assert settings.qdrant_collection != "agent_memory"
    assert settings.qdrant_score_threshold == 0.70


@pytest.mark.asyncio
async def test_qdrant_store_and_search_roundtrip_in_memory(monkeypatch):
    from qdrant_client import AsyncQdrantClient

    from db import qdrant_client

    in_mem = AsyncQdrantClient(":memory:")
    orig_close = in_mem.close

    async def noop_close():
        return None

    in_mem.close = noop_close

    async def fake_get_qdrant():
        return in_mem

    def fake_embed(text: str) -> list[float]:
        lowered = text.lower()
        if "japan" in lowered:
            return _near_vec(0, 0.05) if "travel" in lowered else _unit_vec(0)
        return _unit_vec(1)

    monkeypatch.setattr(qdrant_client, "get_qdrant", fake_get_qdrant)
    monkeypatch.setattr(qdrant_client, "_embed_text", fake_embed)

    try:
        await qdrant_client.ensure_collection()
        await qdrant_client.store_memory("user-1", "travel", "sess-1", "Japan cherry blossom itinerary")
        await qdrant_client.store_memory("user-1", "travel", "sess-1", "Quarterly tax report")
        await qdrant_client.store_memory("user-1", "email", "sess-1", "Japan visa receipt email")

        results = await qdrant_client.search_memory("user-1", "travel", "Japan travel", limit=3)
        assert results == ["Japan cherry blossom itinerary"]
    finally:
        await orig_close()


def test_qdrant_embed_text_uses_google_genai_768d(monkeypatch):
    from db import qdrant_client

    mock_client = MagicMock()
    mock_embedding = MagicMock()
    mock_embedding.values = [0.1] * 768
    mock_client.models.embed_content.return_value = MagicMock(embeddings=[mock_embedding])

    with patch("google.genai.Client", return_value=mock_client) as client_cls:
        vec = qdrant_client._embed_text("hello world")

    assert len(vec) == 768
    client_cls.assert_called_once()
    call_kwargs = mock_client.models.embed_content.call_args.kwargs
    assert call_kwargs["model"] == "gemini-embedding-2"
    assert call_kwargs["contents"] == "hello world"
    assert call_kwargs["config"].output_dimensionality == 768


def test_router_falls_back_to_gemini_when_groq_fails():
    from core import orchestrator

    mock_groq = MagicMock()
    mock_groq.invoke.side_effect = RuntimeError("Groq 503")
    mock_gemini = MagicMock()
    mock_gemini.invoke.return_value = MagicMock(
        content='{"agent": "calendar", "reason": "Schedule meeting", "collaborate": false, "next_agent": null}'
    )

    with (
        patch.object(orchestrator, "_router_llm", mock_groq),
        patch.object(orchestrator, "_router_gemini_llm", mock_gemini),
    ):
        state = orchestrator.router_node({"user_input": "Book a meeting tomorrow", "agent_mode": "auto", "errors": []})

    assert state["current_agent"] == "calendar"
    assert state["routing_reason"] == "Schedule meeting"
    assert state.get("error") is None
    assert len(state["errors"]) == 1
    assert state["errors"][0]["provider"] == "groq"
    assert state["errors"][0]["fallback"] == "gemini"
    assert state["errors"][0]["resolved"] is True


@pytest.mark.asyncio
async def test_router_dual_failure_returns_explicit_error_without_guessing_agent():
    from core import orchestrator

    mock_groq = MagicMock()
    mock_groq.invoke.side_effect = RuntimeError("Groq down")
    mock_gemini = MagicMock()
    mock_gemini.invoke.side_effect = RuntimeError("Gemini down")

    with (
        patch.object(orchestrator, "_router_llm", mock_groq),
        patch.object(orchestrator, "_router_gemini_llm", mock_gemini),
    ):
        routed = orchestrator.router_node({"user_input": "Send an email", "agent_mode": "auto", "errors": []})
        assert routed.get("error")
        assert len(routed["errors"]) == 2
        assert all(err["resolved"] is False for err in routed["errors"])

        orchestrator._graph = None
        state = await orchestrator.run_graph("Send an email", session_id="fail-router", agent_mode="auto")

    assert state["error"] is not None
    assert state["step1_agent"] is None
    assert "unavailable" in state["agent_output"].lower() or "routing failed" in state["agent_output"].lower()

    with (
        patch.object(orchestrator, "_router_llm", mock_groq),
        patch.object(orchestrator, "_router_gemini_llm", mock_gemini),
    ):
        events = [ev async for ev in orchestrator.stream_graph("Send an email", session_id="fail-stream", agent_mode="auto")]

    assert any(ev["type"] == "error" for ev in events)
    assert not any(ev["type"] == "step_start" for ev in events)


def _load_live_env_settings(monkeypatch):
    from dotenv import dotenv_values

    from core.config import Settings

    env_vals = {k: v for k, v in dotenv_values(".env").items() if v is not None}
    groq_key = env_vals.get("GROQ_API_KEY") or os.getenv("GROQ_API_KEY", "")
    gemini_key = env_vals.get("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY", "")
    tavily_key = env_vals.get("TAVILY_API_KEY") or os.getenv("TAVILY_API_KEY", "unused")
    if not groq_key or groq_key.startswith("test-"):
        pytest.fail("GROQ_API_KEY missing or test placeholder in .env")
    if not gemini_key or gemini_key.startswith("test-"):
        pytest.fail("GEMINI_API_KEY missing or test placeholder in .env")

    monkeypatch.setenv("GROQ_API_KEY", groq_key)
    monkeypatch.setenv("GEMINI_API_KEY", gemini_key)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    return Settings(
        _env_file=".env",
        groq_api_key=groq_key,
        gemini_api_key=gemini_key,
        tavily_api_key=tavily_key,
    )


@pytest.mark.skipif(os.getenv("RUN_LIVE_SMOKE") != "1", reason="Set RUN_LIVE_SMOKE=1 to run live model smoke tests")
def test_live_smoke_groq_model(monkeypatch):
    from langchain_core.messages import HumanMessage
    from langchain_groq import ChatGroq

    live = _load_live_env_settings(monkeypatch)
    llm = ChatGroq(
        api_key=live.groq_api_key,
        model=live.groq_model,
        temperature=0.0,
        max_tokens=256,
        reasoning_effort="low",
    )
    resp = llm.invoke([HumanMessage(content="Reply with only the word OK")])
    assert resp.content and "ok" in resp.content.lower()


@pytest.mark.skipif(os.getenv("RUN_LIVE_SMOKE") != "1", reason="Set RUN_LIVE_SMOKE=1 to run live model smoke tests")
def test_live_smoke_gemini_model(monkeypatch):
    from langchain_core.messages import HumanMessage
    from langchain_google_genai import ChatGoogleGenerativeAI

    live = _load_live_env_settings(monkeypatch)
    llm = ChatGoogleGenerativeAI(model=live.gemini_model, google_api_key=live.gemini_api_key, temperature=0.0)
    resp = llm.invoke([HumanMessage(content="Reply with only the word OK")])
    assert resp.content


@pytest.mark.skipif(os.getenv("RUN_LIVE_SMOKE") != "1", reason="Set RUN_LIVE_SMOKE=1 to run live model smoke tests")
def test_live_smoke_gemini_embedding_2(monkeypatch):
    from core import config
    from db import qdrant_client

    live = _load_live_env_settings(monkeypatch)
    monkeypatch.setattr(config, "settings", live)
    monkeypatch.setattr(qdrant_client, "settings", live)
    v_trip = qdrant_client._embed_text("Plan a 5-day spring trip to Tokyo and Kyoto")
    v_query = qdrant_client._embed_text("Japan travel itinerary")
    v_other = qdrant_client._embed_text("Quarterly corporate tax depreciation schedule")

    assert len(v_trip) == 768
    assert all(isinstance(v, float) for v in v_trip)

    def _cos(a: list[float], b: list[float]) -> float:
        dot = sum(x * y for x, y in zip(a, b))
        return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))

    sim_related = _cos(v_trip, v_query)
    sim_unrelated = _cos(v_trip, v_other)
    assert sim_related > sim_unrelated
    print(f"\n[gemini-embedding-2 768d] related={sim_related:.3f}, unrelated={sim_unrelated:.3f}")
