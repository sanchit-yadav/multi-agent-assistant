import json
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient


def _auth(monkeypatch, user_id: str = "test-user") -> dict[str, str]:
    from core.config import settings

    monkeypatch.setattr(settings, "user_tokens", json.dumps({"tok-test": user_id}))
    return {"Authorization": "Bearer tok-test"}


def test_health_reports_all_four_services():
    from api.main import app

    with (
        patch("db.qdrant_client.ensure_collection", new=AsyncMock()),
        patch("api.main.check_redis_health", new=AsyncMock(return_value="ok")),
        patch("api.main.check_qdrant_health", new=AsyncMock(return_value="ok")),
    ):
        with TestClient(app) as client:
            resp = client.get("/health")

    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert set(data["services"].keys()) == {"api", "postgres", "redis", "qdrant"}
    assert data["services"]["postgres"] == "ok"


def test_chat_rejects_invalid_pydantic_payload(monkeypatch):
    from api.main import app

    headers = _auth(monkeypatch)
    with patch("db.qdrant_client.ensure_collection", new=AsyncMock()):
        with TestClient(app) as client:
            empty = client.post("/chat", json={"message": "   ", "agent_mode": "auto"}, headers=headers)
            bad_mode = client.post("/chat", json={"message": "Hi", "agent_mode": "finance"}, headers=headers)

    assert empty.status_code == 422
    assert bad_mode.status_code == 422


def test_chat_guardrails_block_spam_and_oversized_messages(monkeypatch):
    from api.main import app

    headers = _auth(monkeypatch)
    with (
        patch("db.qdrant_client.ensure_collection", new=AsyncMock()),
        patch("api.main.get_rate_limit_count", new=AsyncMock(return_value=0)),
    ):
        with TestClient(app) as client:
            spam = client.post("/chat", json={"message": "zzzzzzzzzzzzzz hello", "session_id": "g1"}, headers=headers)
            loud = client.post(
                "/chat",
                json={"message": "THIS IS AN ALL CAPS SPAM MESSAGE TEST THAT HAS OVER FIFTY LETTERS HERE", "session_id": "g1"},
                headers=headers,
            )

    assert spam.status_code == 400
    assert loud.status_code == 400


def test_chat_enforces_hourly_rate_limit(monkeypatch):
    from api.main import MAX_REQUESTS_PER_HOUR, app

    headers = _auth(monkeypatch)
    with (
        patch("db.qdrant_client.ensure_collection", new=AsyncMock()),
        patch("api.main.get_rate_limit_count", new=AsyncMock(return_value=MAX_REQUESTS_PER_HOUR)),
    ):
        with TestClient(app) as client:
            resp = client.post("/chat", json={"message": "Hello", "session_id": "rl-full"}, headers=headers)

    assert resp.status_code == 429
    assert "Rate limit" in resp.json()["detail"]


def test_chat_returns_500_and_logs_error_when_graph_raises(monkeypatch):
    from api.main import app

    headers = _auth(monkeypatch)
    with (
        patch("db.qdrant_client.ensure_collection", new=AsyncMock()),
        patch("api.main.get_rate_limit_count", new=AsyncMock(return_value=0)),
        patch("api.main.increment_rate_limit", new=AsyncMock(return_value=1)),
        patch("api.main.run_graph", new=AsyncMock(side_effect=RuntimeError("boom"))),
    ):
        with TestClient(app) as client:
            resp = client.post("/chat", json={"message": "Trigger error", "session_id": "err-sess"}, headers=headers)
            assert resp.status_code == 500
            errs = client.get("/logs/errors", headers=headers)
            assert errs.status_code == 200
            assert any(e["provider"] == "langgraph" and e["resolved"] is False for e in errs.json())


def test_logs_actions_filters_by_agent(monkeypatch):
    from api.main import app

    headers = _auth(monkeypatch)
    state_email = {
        "current_agent": "email",
        "agent_output": "Draft ready.",
        "step1_agent": "Email Agent",
        "step1_reply": "Draft ready.",
        "step2_agent": None,
        "step2_reply": None,
        "next_agent": None,
        "provider": "groq",
        "actions": [{"agent": "email", "action": "draft_email", "detail": "unique-filter-check", "status": "success"}],
        "errors": [],
        "pending_actions": [],
    }

    with (
        patch("db.qdrant_client.ensure_collection", new=AsyncMock()),
        patch("api.main.store_memory", new=AsyncMock()),
        patch("api.main.get_rate_limit_count", new=AsyncMock(return_value=0)),
        patch("api.main.increment_rate_limit", new=AsyncMock(return_value=1)),
        patch("api.main.run_graph", new=AsyncMock(return_value=state_email)),
    ):
        with TestClient(app) as client:
            client.post("/chat", json={"message": "Draft email", "agent_mode": "email", "session_id": "filter-sess"}, headers=headers)
            email_logs = client.get("/logs/actions", params={"agent": "email"}, headers=headers).json()
            travel_logs = client.get("/logs/actions", params={"agent": "travel"}, headers=headers).json()

    assert any(row["detail"] == "unique-filter-check" for row in email_logs)
    assert all(row["agent"] == "travel" for row in travel_logs)
