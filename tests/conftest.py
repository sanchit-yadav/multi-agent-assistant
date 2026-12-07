import os
import sys

import pytest

os.environ.setdefault("GROQ_API_KEY",   "test-groq-key")
os.environ.setdefault("GEMINI_API_KEY", "test-gemini-key")
os.environ.setdefault("TAVILY_API_KEY", "test-tavily-key")
os.environ.setdefault("APP_ENV",        "test")
os.environ.setdefault("DATABASE_URL",   "sqlite+aiosqlite:///./test.db")
os.environ.setdefault("REDIS_URL",      "redis://localhost:6379/0")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture(autouse=True)
def set_env(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY",   "test-groq-key")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("TAVILY_API_KEY", "test-tavily-key")
    monkeypatch.setenv("APP_ENV",        "test")
    from core import observability, resilience
    from core.config import settings
    from db import redis_client

    monkeypatch.setattr(settings, "langfuse_public_key", "")
    monkeypatch.setattr(settings, "langfuse_secret_key", "")
    observability.reset_langfuse_client()
    resilience.reset_groq_circuit_breaker()
    redis_client._fallback_rl.clear()
    redis_client._fallback_memory.clear()
    redis_client._fallback_locks.clear()
    redis_client._redis_retry_after = 0.0
    yield
    observability.reset_langfuse_client()
    resilience.reset_groq_circuit_breaker()
    redis_client._fallback_rl.clear()
    redis_client._fallback_memory.clear()
    redis_client._fallback_locks.clear()
    redis_client._redis_retry_after = 0.0
