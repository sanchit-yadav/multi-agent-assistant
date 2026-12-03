import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient


def test_circuit_breaker_closed_open_half_open_transitions():
    from core.resilience import CircuitBreaker, CircuitState

    now = [100.0]
    cb = CircuitBreaker(
        name="groq-test",
        failure_threshold=2,
        cooldown_seconds=10.0,
        half_open_max_calls=1,
        clock=lambda: now[0],
    )

    assert cb.state == CircuitState.CLOSED
    assert cb.allow_request() is True

    cb.record_failure()
    assert cb.state == CircuitState.CLOSED
    assert cb.allow_request() is True

    # Threshold reached -> OPEN
    cb.record_failure()
    assert cb.state == CircuitState.OPEN
    assert cb.allow_request() is False

    # Still within cooldown -> remains OPEN
    now[0] += 5.0
    assert cb.allow_request() is False

    # Cooldown elapsed -> HALF_OPEN allows one probe call, blocks concurrent callers
    now[0] += 6.0
    assert cb.allow_request() is True
    assert cb.state == CircuitState.HALF_OPEN
    assert cb.allow_request() is False

    # Probe failure -> back to OPEN with fresh cooldown
    cb.record_failure()
    assert cb.state == CircuitState.OPEN
    assert cb.allow_request() is False

    # Cooldown elapsed again -> HALF_OPEN -> probe succeeds -> CLOSED
    now[0] += 11.0
    assert cb.allow_request() is True
    cb.record_success()
    assert cb.state == CircuitState.CLOSED
    assert cb.allow_request() is True


def test_router_uses_groq_json_schema_strict_and_records_usage():
    from langchain_core.messages import AIMessage
    from langchain_groq import ChatGroq

    from core import orchestrator
    from core.pydantic_schemas import RoutingDecision

    fake_decision = RoutingDecision(
        agent="research",
        reason="Requires web search",
        collaborate=False,
        next_agent=None,
    )
    fake_raw = AIMessage(
        content=fake_decision.model_dump_json(),
        usage_metadata={"input_tokens": 120, "output_tokens": 25, "total_tokens": 145},
    )
    captured_kwargs: dict = {}

    fake_runnable = MagicMock()
    fake_runnable.invoke.return_value = {
        "raw": fake_raw,
        "parsed": fake_decision,
        "parsing_error": None,
    }

    fake_groq = MagicMock(spec=ChatGroq)

    def _fake_with_structured(schema, **kwargs):
        captured_kwargs.update(kwargs)
        return fake_runnable

    fake_groq.with_structured_output.side_effect = _fake_with_structured

    with patch.object(orchestrator, "_router_llm", fake_groq):
        res = orchestrator.router_node({"user_input": "What is the price of Bitcoin?", "agent_mode": "auto"})

    assert captured_kwargs["method"] == "json_schema"
    assert captured_kwargs["strict"] is True
    assert captured_kwargs["include_raw"] is True
    assert res["current_agent"] == "research"
    assert res["provider"] == "groq"
    assert res["telemetry"][0]["input_tokens"] == 120
    assert res["telemetry"][0]["output_tokens"] == 25
    assert res["telemetry"][0]["tokens_estimated"] is False


def test_router_skips_groq_when_circuit_breaker_open():
    from core import orchestrator
    from core.pydantic_schemas import RoutingDecision
    from core.resilience import CircuitBreaker

    now = [0.0]
    breaker = CircuitBreaker("groq", failure_threshold=1, cooldown_seconds=60.0, clock=lambda: now[0])
    breaker.record_failure()

    mock_groq = MagicMock()
    mock_gemini = MagicMock()
    mock_gemini.invoke.return_value = MagicMock(
        content=RoutingDecision(agent="email", reason="Email request").model_dump_json()
    )

    with (
        patch.object(orchestrator, "_router_llm", mock_groq),
        patch.object(orchestrator, "_router_gemini_llm", mock_gemini),
        patch.object(orchestrator, "get_groq_circuit_breaker", return_value=breaker),
    ):
        res = orchestrator.router_node({"user_input": "Send an email", "agent_mode": "auto"})

    mock_groq.invoke.assert_not_called()
    mock_groq.with_structured_output.assert_not_called()
    assert res["current_agent"] == "email"
    assert res["provider"] == "gemini"
    assert res["errors"][0]["provider"] == "groq"
    assert res["errors"][0]["resolved"] is True


def test_research_stream_emits_incrementally_and_strips_split_unverified_urls():
    from langchain_core.messages import AIMessageChunk

    from agents.research_agent import ResearchAgent

    agent = ResearchAgent()
    search_payload = {
        "ok": True,
        "provider": "tavily",
        "results": [
            {
                "title": "Verified",
                "url": "https://verified.example/guide",
                "content": "Official guide",
            }
        ],
        "error": "",
    }
    chunks = [
        AIMessageChunk(content="Hello "),
        AIMessageChunk(content="world! "),
        AIMessageChunk(content="See https://ver"),
        AIMessageChunk(content="ified.example/guide "),
        AIMessageChunk(content="not https://evil"),
        AIMessageChunk(content=".example/phish."),
    ]
    agent._groq = MagicMock()
    agent._groq.stream.return_value = iter(chunks)

    emitted_early: list[str] = []

    def _sink(ev: dict):
        if ev.get("type") == "token":
            emitted_early.append(ev["token"])

    with patch("tools.search_tool.search_with_status", return_value=search_payload):
        yielded = list(agent.chat_stream("Search guide", event_sink=_sink))

    # Incremental: more than one yielded chunk instead of waiting for entire response
    assert len(yielded) >= 3
    full = "".join(yielded)
    assert full == "".join(emitted_early)
    assert "Hello world!" in full
    assert "https://verified.example/guide" in full
    assert "https://evil.example/phish" not in full
    assert "[unverified-url-removed]" in full


@pytest.mark.asyncio
async def test_qdrant_uses_native_async_embed_without_to_thread(monkeypatch):
    from db import qdrant_client

    qdrant_client.reset_qdrant_clients()
    fake_aio_embed = AsyncMock(return_value=SimpleNamespace(embeddings=[SimpleNamespace(values=[0.1, 0.2, 0.3])]))
    fake_client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(embed_content=fake_aio_embed)))
    fake_qdrant = SimpleNamespace(upsert=AsyncMock())

    monkeypatch.setattr(qdrant_client, "_get_genai_client", lambda: fake_client)
    monkeypatch.setattr(qdrant_client, "get_qdrant", AsyncMock(return_value=fake_qdrant))

    with patch("db.qdrant_client.asyncio.to_thread", side_effect=AssertionError("blocking to_thread should not be used")):
        await qdrant_client.store_memory("user-1", "research", "sess-1", "Remember Tokyo hotel")

    fake_aio_embed.assert_awaited_once()
    fake_qdrant.upsert.assert_awaited_once()
    qdrant_client.reset_qdrant_clients()


@pytest.mark.asyncio
async def test_sessions_memory_and_metrics_user_isolation(tmp_path):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from api import main
    from core.config import settings
    from db import postgres

    test_db = tmp_path / "phase2_api.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{test_db.as_posix()}")
    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(postgres.Base.metadata.create_all)

    orig_engine = postgres.engine
    orig_maker = postgres.AsyncSessionLocal
    orig_main_maker = main.AsyncSessionLocal
    postgres.engine = engine
    postgres.AsyncSessionLocal = session_maker
    main.AsyncSessionLocal = session_maker

    orig_tokens = settings.user_tokens
    settings.user_tokens = "alice:tok-alice,bob:tok-bob"

    async def override_get_db():
        async with session_maker() as db:
            try:
                yield db
                await db.commit()
            except Exception:
                await db.rollback()
                raise

    main.app.dependency_overrides[main.get_db] = override_get_db

    try:
        async def _run_fake_graph(prompt, **kwargs):
            uid = kwargs.get("user_id", "")
            return {
                "current_agent": "research",
                "step1_agent": "Research Agent",
                "step1_input": prompt,
                "step1_reply": f"Reply for {uid}: {prompt}",
                "step2_agent": None,
                "step2_input": None,
                "step2_reply": None,
                "next_agent": None,
                "agent_output": f"Reply for {uid}: {prompt}",
                "provider": "groq",
                "actions": [{"agent": "research", "action": "web_search", "detail": "ok", "status": "success"}],
                "errors": [],
                "pending_actions": [],
                "telemetry": [
                    {
                        "agent": "router",
                        "provider": "groq",
                        "model": settings.groq_model,
                        "latency_ms": 40,
                        "fallback_used": False,
                        "success": True,
                        "input_tokens": 100,
                        "output_tokens": 20,
                        "total_tokens": 120,
                        "tokens_estimated": False,
                    },
                    {
                        "agent": "research",
                        "provider": "gemini",
                        "model": settings.gemini_model,
                        "latency_ms": 200,
                        "fallback_used": True,
                        "success": True,
                        "input_tokens": 400,
                        "output_tokens": 100,
                        "total_tokens": 500,
                        "tokens_estimated": True,
                    },
                ],
            }

        with (
            patch.object(main, "run_graph", side_effect=_run_fake_graph),
            patch.object(main, "increment_rate_limit", new=AsyncMock()),
            patch.object(main, "get_rate_limit_count", new=AsyncMock(return_value=0)),
            patch.object(main, "store_memory", new=AsyncMock()),
            patch.object(main, "clear_hot_memory", new=AsyncMock(return_value=0)),
            patch.object(main, "delete_user_vectors", new=AsyncMock(return_value=(True, ""))),
        ):
            with TestClient(main.app) as client:
                r1 = client.post(
                    "/chat",
                    headers={"Authorization": "Bearer tok-alice", "X-Request-ID": "req-alice-001"},
                    json={"message": "Research quantum news", "session_id": "sess-alice-1", "agent_mode": "auto"},
                )
                assert r1.status_code == 200
                assert r1.headers["X-Request-ID"] == "req-alice-001"

                r2 = client.post(
                    "/chat",
                    headers={"Authorization": "Bearer tok-bob"},
                    json={"message": "Bob secret research", "session_id": "sess-bob-1", "agent_mode": "auto"},
                )
                assert r2.status_code == 200
                assert len(r2.headers["X-Request-ID"]) >= 8

                # Sessions list is isolated per user and paginated
                alice_sessions = client.get("/sessions?limit=10&offset=0", headers={"Authorization": "Bearer tok-alice"})
                assert alice_sessions.status_code == 200
                s_data = alice_sessions.json()
                assert s_data["total"] == 1
                assert s_data["sessions"][0]["session_id"] == "sess-alice-1"

                # Rename session title works for owner, forbidden/404 for Bob
                renamed = client.patch(
                    "/sessions/sess-alice-1",
                    headers={"Authorization": "Bearer tok-alice"},
                    json={"title": "Quantum Research"},
                )
                assert renamed.status_code == 200
                assert renamed.json()["title"] == "Quantum Research"

                bob_rename = client.patch(
                    "/sessions/sess-alice-1",
                    headers={"Authorization": "Bearer tok-bob"},
                    json={"title": "Hacked"},
                )
                assert bob_rename.status_code == 404

                # Memory reload endpoint isolated per user
                alice_mem = client.get("/memory/sess-alice-1", headers={"Authorization": "Bearer tok-alice"})
                assert alice_mem.status_code == 200
                msgs = alice_mem.json()["messages"]
                assert len(msgs) == 2
                assert msgs[0]["role"] == "user"
                assert msgs[1]["role"] == "assistant"

                bob_reads_alice = client.get("/memory/sess-alice-1", headers={"Authorization": "Bearer tok-bob"})
                assert bob_reads_alice.status_code == 200
                assert bob_reads_alice.json()["messages"] == []

                # Metrics summary endpoint isolated per user, includes actual vs estimated + cost
                metrics = client.get("/metrics/summary", headers={"Authorization": "Bearer tok-alice"})
                assert metrics.status_code == 200
                m = metrics.json()
                assert m["total_requests"] == 2
                assert m["fallback_count"] == 1
                assert m["total_tokens"] == 620
                assert m["has_estimated_tokens"] is True
                assert m["actual_requests_count"] == 1
                assert m["estimated_requests_count"] == 1
                assert m["total_cost_usd"] > 0
                assert "research" in m["by_agent"]
                assert m["by_agent"]["research"]["p95_latency_ms"] >= 200
    finally:
        settings.user_tokens = orig_tokens
        main.app.dependency_overrides.clear()
        postgres.engine = orig_engine
        postgres.AsyncSessionLocal = orig_maker
        main.AsyncSessionLocal = orig_main_maker
        await engine.dispose()


def test_structured_json_logs_carry_request_id_and_redact_pii(monkeypatch):
    from core.config import settings
    from core.logger import configure_logger, logger
    from core.request_context import reset_request_context, set_request_context

    captured: list[str] = []
    monkeypatch.setattr(settings, "log_json_enabled", True)
    configure_logger(sink=captured.append)

    tokens = set_request_context(request_id="req-trace-99", user_id="user-42")
    try:
        logger.info("Sending email to alice@example.com with Bearer sk-secretkey1234567890")
    finally:
        reset_request_context(tokens)
        configure_logger()

    assert len(captured) == 1
    parsed = json.loads(captured[0])
    assert parsed["request_id"] == "req-trace-99"
    assert parsed["user_id"] == "user-42"
    assert "alice@example.com" not in parsed["message"]
    assert "sk-secretkey1234567890" not in parsed["message"]


@pytest.mark.asyncio
async def test_agent_async_execution_and_circuit_breaker_failover():
    from langchain_core.messages import AIMessage

    from agents.travel_agent import TravelAgent
    from core.resilience import CircuitBreaker

    now = [0.0]
    breaker = CircuitBreaker("groq", failure_threshold=1, cooldown_seconds=60.0, clock=lambda: now[0])
    breaker.record_failure()

    agent = TravelAgent()
    agent._groq = MagicMock()
    agent._gemini = MagicMock()
    agent._gemini.ainvoke = AsyncMock(
        return_value=AIMessage(
            content="Here are Kyoto highlights.",
            usage_metadata={"input_tokens": 50, "output_tokens": 20, "total_tokens": 70},
        )
    )
    agent._gemini.bind_tools.return_value = agent._gemini

    with patch("agents.base_agent.get_groq_circuit_breaker", return_value=breaker):
        reply = await agent.achat("Plan a weekend in Kyoto")

    agent._groq.invoke.assert_not_called()
    assert agent.last_provider == "gemini"
    assert "Kyoto" in reply
    assert agent.token_usage["total_tokens"] == 70
    assert agent.token_usage["tokens_estimated"] is False


@pytest.mark.asyncio
async def test_research_agent_async_stream_and_async_search():
    from langchain_core.messages import AIMessageChunk

    from agents.research_agent import ResearchAgent

    async def _fake_astream(_msgs):
        for piece in ["Summary from https://ver", "ified.example/doc and https://bad.evil/x."]:
            yield AIMessageChunk(content=piece)

    agent = ResearchAgent()
    agent._groq = MagicMock()
    agent._groq.astream = _fake_astream

    async_search_mock = AsyncMock(
        return_value={
            "ok": True,
            "provider": "tavily",
            "results": [{"title": "Doc", "url": "https://verified.example/doc", "content": "Valid"}],
            "error": "",
        }
    )
    with patch("tools.search_tool.asearch_with_status", new=async_search_mock):
        chunks = [tok async for tok in agent.achat_stream("Check docs")]

    full = "".join(chunks)
    async_search_mock.assert_awaited_once()
    assert "https://verified.example/doc" in full
    assert "https://bad.evil/x" not in full
    assert "[unverified-url-removed]" in full


@pytest.mark.asyncio
async def test_travel_agent_native_async_maps_tools():
    from agents.travel_agent import TravelAgent

    agent = TravelAgent()
    with (
        patch("tools.maps_tool.asearch_place", new=AsyncMock(return_value={"name": "Kyoto", "latitude": "35.0", "longitude": "135.7", "map_url": "https://www.openstreetmap.org/#map=14/35.0/135.7"})),
        patch("tools.maps_tool.aget_nearby_places", new=AsyncMock(return_value=[{"name": "Kiyomizu-dera", "type": "temple"}])),
    ):
        r1, stop1 = await agent._aexecute_tool_call("search_place_info", {"query": "Kyoto"})
        r2, stop2 = await agent._aexecute_tool_call("find_nearby_places", {"lat": 35.0, "lon": 135.7, "category": "tourism"})

    assert stop1 is False and "Kyoto" in r1
    assert stop2 is False and "Kiyomizu-dera" in r2


@pytest.mark.asyncio
async def test_async_search_and_maps_tools_end_to_end():
    from tools import maps_tool, search_tool

    # AsyncTavilyClient happy path
    fake_tavily = SimpleNamespace(
        search=AsyncMock(
            return_value={"results": [{"title": "T1", "url": "https://t1.example", "content": "C1"}]}
        )
    )
    search_tool._async_tavily_cache = None
    with patch("tavily.AsyncTavilyClient", return_value=fake_tavily):
        res = await search_tool.asearch_with_status("python")
    assert res["ok"] is True
    assert res["provider"] == "tavily"
    assert res["results"][0]["url"] == "https://t1.example"

    # AsyncTavilyClient failure -> DDGS fallback -> dual failure
    failing_tavily = SimpleNamespace(search=AsyncMock(side_effect=RuntimeError("tavily down")))
    search_tool._async_tavily_cache = None
    with (
        patch("tavily.AsyncTavilyClient", return_value=failing_tavily),
        patch("tools.search_tool._ddgs_sync", return_value=[{"title": "D", "url": "https://d.example", "content": "ok"}]),
    ):
        ddg_res = await search_tool.asearch_with_status("python")
    assert ddg_res["ok"] is True and ddg_res["provider"] == "duckduckgo"

    with (
        patch("tools.search_tool._ddgs_sync", side_effect=RuntimeError("ddgs down")),
        patch("tavily.AsyncTavilyClient", return_value=failing_tavily),
    ):
        fail_res = await search_tool.asearch_with_status("python")
    assert fail_res["ok"] is False

    # Async Maps tools
    maps_tool.clear_maps_cache()
    get_resp = MagicMock()
    get_resp.raise_for_status.return_value = None
    get_resp.json.return_value = [{"display_name": "Kyoto, Japan", "lat": "35.01", "lon": "135.76"}]

    post_resp = MagicMock()
    post_resp.raise_for_status.return_value = None
    post_resp.json.return_value = {"elements": [{"tags": {"name": "Arashiyama", "tourism": "attraction"}}]}

    fake_client = SimpleNamespace(
        is_closed=False,
        get=AsyncMock(return_value=get_resp),
        post=AsyncMock(return_value=post_resp),
        aclose=AsyncMock(),
    )
    with patch("tools.maps_tool._get_async_client", return_value=fake_client):
        p1 = await maps_tool.asearch_place("Kyoto")
        p2 = await maps_tool.asearch_place("Kyoto")  # cached
        n1 = await maps_tool.aget_nearby_places(35.01, 135.76, "tourism")
        bad = await maps_tool.aget_nearby_places(999, 135.76, "tourism")
    assert p1 == p2 and p1["latitude"] == "35.01"
    assert fake_client.get.await_count == 1
    assert n1 == [{"name": "Arashiyama", "type": "attraction"}]
    assert bad == []


@pytest.mark.asyncio
async def test_base_agent_achat_stream_failover_and_tool_loop():
    from langchain_core.messages import AIMessageChunk

    from agents.base_agent import BaseAgent, ProviderUnavailableError

    async def _failing_groq(_msgs):
        yield AIMessageChunk(content="partial ")
        raise RuntimeError("groq dropped")

    async def _ok_gemini(_msgs):
        yield AIMessageChunk(content="recovered")

    agent = BaseAgent()
    agent._groq = MagicMock()
    agent._groq.astream = _failing_groq
    agent._gemini = MagicMock()
    agent._gemini.astream = _ok_gemini

    events: list[dict] = []
    tokens = [tok async for tok in agent.achat_stream("Hello", event_sink=events.append)]
    assert tokens == ["recovered"]
    assert agent.last_provider == "gemini"
    assert any(e.get("type") == "reset" for e in events)

    # Dual failure raises ProviderUnavailableError and cleans user message from history
    async def _failing_gem(_msgs):
        raise RuntimeError("gemini down")
        yield  # pragma: no cover

    agent2 = BaseAgent()
    agent2._groq = MagicMock()
    agent2._groq.astream = _failing_groq
    agent2._gemini = MagicMock()
    agent2._gemini.astream = _failing_gem
    with pytest.raises(ProviderUnavailableError):
        _ = [tok async for tok in agent2.achat_stream("Hello")]
    assert agent2.history == []


@pytest.mark.asyncio
async def test_base_agent_achat_tool_loop_and_dual_failure():
    from langchain_core.messages import AIMessage

    from agents.base_agent import BaseAgent, ProviderUnavailableError

    class DummyToolAgent(BaseAgent):
        TOOLS = []
        MAX_TOOL_ROUNDS = 2

        def _execute_tool_call(self, name: str, args: dict, timezone: str | None = None):
            return f"ran:{name}:{args.get('x', '')}", False

    agent = DummyToolAgent()
    agent._groq = MagicMock()
    agent._groq.ainvoke = AsyncMock(
        side_effect=[
            AIMessage(
                content="",
                tool_calls=[{"name": "ping", "args": {"x": "42"}, "id": "tc-1", "type": "tool_call"}],
                usage_metadata={"input_tokens": 20, "output_tokens": 10, "total_tokens": 30},
            ),
            AIMessage(
                content="Done!",
                usage_metadata={"input_tokens": 35, "output_tokens": 5, "total_tokens": 40},
            ),
        ]
    )
    reply = await agent.achat("Run ping")
    assert reply == "Done!"
    assert agent.token_usage["total_tokens"] == 70

    # Dual async invoke failure raises ProviderUnavailableError and rolls back history
    bad_agent = BaseAgent()
    bad_agent._groq = MagicMock()
    bad_agent._groq.ainvoke = AsyncMock(side_effect=RuntimeError("groq fail"))
    bad_agent._gemini = MagicMock()
    bad_agent._gemini.ainvoke = AsyncMock(side_effect=RuntimeError("gem fail"))
    with pytest.raises(ProviderUnavailableError):
        await bad_agent.achat("Fail")
    assert bad_agent.history == []
    assert len(bad_agent.errors) == 2


@pytest.mark.asyncio
async def test_postgres_session_fallback_delete_and_empty_metrics(tmp_path):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from db import postgres

    db_file = tmp_path / "pg_extra.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(postgres.Base.metadata.create_all)

    try:
        async with maker() as db:
            # Legacy session present only in conversation_histories (no chat_sessions row yet)
            await postgres.save_message(db, "u1", "legacy-s1", "email", "user", "Check inbox")
            await postgres.save_message(db, "u1", "legacy-s1", "email", "assistant", "Done")
            await db.commit()

            items, total = await postgres.list_user_sessions(db, "u1", limit=10, offset=0)
            assert total == 1
            assert items[0]["session_id"] == "legacy-s1"
            assert items[0]["message_count"] == 2

            renamed = await postgres.rename_chat_session(db, "u1", "legacy-s1", "Inbox Review")
            assert renamed is not None and renamed["title"] == "Inbox Review"
            await db.commit()

            msgs, title, msg_total = await postgres.list_session_messages(db, "u1", "legacy-s1")
            assert msg_total == 2 and title == "Inbox Review"
            assert [m["role"] for m in msgs] == ["user", "assistant"]

            deleted_sessions = await postgres.delete_chat_session(db, "u1", "legacy-s1")
            assert deleted_sessions == 1
            await db.commit()

            empty_metrics = await postgres.get_metrics_summary(db, "u-empty", window_days=7)
            assert empty_metrics["total_requests"] == 0
            assert empty_metrics["by_agent"] == {}
    finally:
        await engine.dispose()



