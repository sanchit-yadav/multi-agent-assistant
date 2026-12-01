import os
import sys
import pytest
import pytest_asyncio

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
    yield