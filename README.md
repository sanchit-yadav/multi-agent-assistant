# 🤖 Multi-Agent Personal Assistant

> An enterprise-ready multi-agent AI assistant built with **LangGraph**, **FastAPI**, and **Streamlit** that orchestrates 4 specialized agents — **Email**, **Research**, **Calendar**, and **Travel** — with dual-provider LLM failover (Groq $\rightarrow$ Gemini), real-time SSE token streaming, multi-tier memory (Redis, PostgreSQL/SQLite, Qdrant), defense-in-depth guardrails, and GitHub Actions CI.

[![CI Suite](https://github.com/sanchit-yadav/multi-agent-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/sanchit-yadav/multi-agent-assistant/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.13+-blue?logo=python)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit)
![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph-1C3C3C)
![Groq](https://img.shields.io/badge/LLM-Groq%20GPT--OSS%20120B-orange)
![Gemini](https://img.shields.io/badge/LLM-Gemini%203.5%20Flash--Lite-blue?logo=google)
![License](https://img.shields.io/badge/License-MIT-green)

---

## 🚀 Live Demo
[Click here to view the deployed project](https://multi-agent-assistant-oxdrukcj9xtapruvcettv5.streamlit.app/)

---

## 🎥 Demo

### Agent Collaboration
![Collaborate demo](Demo/demo-collaborate.gif)

### Real-time Streaming
![Streaming demo](Demo/demo-streaming.gif)

### Logs Dashboard
![Dashboard demo](Demo/demo-dashboard.gif)

> **⚠️ Demo deployment notice:** Public hosted demos use `DEMO_MODE=true` and do **not** connect to the developer's personal Gmail/Calendar accounts. Email and Calendar agents simulate actions safely until you configure your own API keys and Google OAuth credentials — see [Quick Start](#-quick-start).

---

## 🏗️ Architecture

```
Streamlit UI (app.py)
        │  SSE (POST /chat/stream) & REST (/health, /logs/*, /memory/*)
        ▼
FastAPI Backend (api/main.py)
  ├── Guardrails (core/guardrails.py)        ← blocks empty, >4000 char, spam & prompt injection
  ├── Rate Limiter (db/redis_client.py)      ← sliding-window cap (50 req/hr/session, in-memory fallback)
  └── LangGraph Orchestrator (core/orchestrator.py)
        ├── Auto / Collaborate Router (Groq openai/gpt-oss-120b → Gemini 3.5 Flash-Lite fallback) or Manual Bypass
        ├── 📧 EmailAgent     → Gmail API (OAuth2) + EmailSendAction / EmailReadAction
        ├── 🔍 ResearchAgent  → Tavily Search (DuckDuckGo fallback)
        ├── 📅 CalendarAgent  → Google Calendar API (OAuth2) + CalendarCreateAction / CalendarListAction
        └── ✈️ TravelAgent    → OpenStreetMap Nominatim + Overpass API
              │
              ├── LLM Failover (agents/base_agent.py): Groq openai/gpt-oss-120b → Gemini 3.5 Flash-Lite
              ├── Hot Memory:   Redis (1h TTL, graceful in-memory fallback)
              ├── Persistence:  PostgreSQL / SQLite via SQLAlchemy Async (ConversationHistory, ActionLog, ErrorLog)
              ├── Vector RAG:   Qdrant + Gemini gemini-embedding-2 (768d, collection agent_memory_v2_gemini_emb2_768)
              └── Telemetry:    Loguru + LangSmith + Langfuse
```

### Dual-Tier LLM Failover
```
Groq openai/gpt-oss-120b fails (sync or mid-stream)
   → auto-switches to Gemini 3.5 Flash-Lite
   → records ErrorLog (resolved=true) to DB
   → streams/returns response without interrupting the user
```

### Agent-to-Agent Collaboration
```
"Research the best season to visit Japan and create a calendar reminder"
   → Step 1: ResearchAgent searches live web & streams findings
   → Handoff: Step 1 output passed as context to CalendarAgent
   → Step 2: CalendarAgent schedules/simulates the reminder
   → Both steps stream live and render separately in the UI
```

---

## ✨ Features

- **4 Specialized Agents** — `EmailAgent`, `ResearchAgent`, `CalendarAgent`, and `TravelAgent`, each built on `BaseAgent` with structured Pydantic v2 tool contracts.
- **LangGraph Orchestration** — Supports `Auto-Route`, `Collaborate` (2-agent pipeline), and manual agent lock modes.
- **Real-Time SSE Streaming** — `POST /chat/stream` streams tokens live from Groq/Gemini to Streamlit without blocking the FastAPI event loop; JSON tool actions are buffered once and executed safely without duplicate LLM calls.
- **Automatic Provider & Tool Fallbacks** — Groq $\rightarrow$ Gemini failover on every agent (both sync and streaming), plus Tavily $\rightarrow$ DuckDuckGo failover for web search.
- **Multi-Tier Memory Architecture** — Redis hot session cache (with automatic in-memory fallback when Redis is offline), PostgreSQL/SQLite relational persistence (`ConversationHistory`, `ActionLog`, `ErrorLog`), and Qdrant vector semantic memory.
- **Defense-in-Depth Guardrails** — Input validation blocks empty, oversized, spam, and prompt-injection payloads; Pydantic validators enforce valid email addresses, `YYYY-MM-DD` dates, and `HH:MM` times before any external API call runs.
- **Observability & Logs Dashboard** — Built-in Streamlit dashboard tracking API/PostgreSQL/Redis/Qdrant health, filterable action logs, and auto-resolved failover errors, alongside LangSmith, Langfuse, and Loguru support.
- **CI & Automated Testing** — 60-item `pytest` suite (59 offline mocked + integration tests and 1 optional live-LLM routing eval) + Ruff linting via GitHub Actions.

---

## 🤖 Agent Overview

| Agent | Primary LLM & Fallback | Tools & APIs | Validation & Safety |
|-------|------------------------|--------------|---------------------|
| 📧 Email (`email`) | Groq `openai/gpt-oss-120b` $\rightarrow$ `gemini-3.5-flash-lite` | Gmail API (`send`, `read`) | `EmailSendAction` (`EmailStr`), `DEMO_MODE` guard |
| 🔍 Research (`research`) | Groq `openai/gpt-oss-120b` $\rightarrow$ `gemini-3.5-flash-lite` | Tavily Search $\rightarrow$ DuckDuckGo | Source-cited prompt enrichment |
| 📅 Calendar (`calendar`) | Groq `openai/gpt-oss-120b` $\rightarrow$ `gemini-3.5-flash-lite` | Google Calendar API (`create`, `list`) | `CalendarCreateAction` (`YYYY-MM-DD`, `HH:MM`, 1–24h), `DEMO_MODE` guard |
| ✈️ Travel (`travel`) | Groq `openai/gpt-oss-120b` $\rightarrow$ `gemini-3.5-flash-lite` | OpenStreetMap Nominatim + Overpass | `TravelSearchPlace`, `TravelNearby` |
| 🧭 Orchestrator | Groq `openai/gpt-oss-120b` $\rightarrow$ `gemini-3.5-flash-lite` | LangGraph `StateGraph` | `RoutingDecision` schema + explicit error on dual failure |

---

## 🛠️ Tech Stack

| Layer | Technology |
|-------|------------|
| Language | Python 3.13+ |
| Backend API | FastAPI + Uvicorn (SSE streaming + REST) |
| Frontend UI | Streamlit |
| Orchestration | LangGraph (`StateGraph`) + LangChain Core |
| LLMs | Groq (`openai/gpt-oss-120b`) & Google Gemini (`gemini-3.5-flash-lite`) |
| Databases | PostgreSQL (`asyncpg`) / SQLite (`aiosqlite`), Redis, Qdrant |
| External APIs | Gmail API, Google Calendar API, Tavily, DuckDuckGo, OpenStreetMap |
| Observability | Loguru, LangSmith, Langfuse |
| Validation & Tooling | Pydantic v2, `uv`, Ruff, pytest + pytest-cov, Docker Compose, GitHub Actions |

---

## 🚀 Quick Start

### 1. Clone the repository
```bash
git clone https://github.com/sanchit-yadav/multi-agent-assistant.git
cd multi-agent-assistant
```

### 2. Install dependencies (using `uv` or `pip`)
```bash
# Recommended (with uv):
uv sync

# Or with venv + pip:
python -m venv .venv
source .venv/bin/activate        # Mac/Linux
.venv\Scripts\activate           # Windows
pip install -r requirements.txt
```

### 3. Configure environment variables
```bash
cp .env.example .env
```
Fill in `.env`:
```env
GROQ_API_KEY=your_groq_api_key_here
GEMINI_API_KEY=your_gemini_api_key_here
TAVILY_API_KEY=your_tavily_api_key_here
DEMO_MODE=true
```
*(Optional: set `DATABASE_URL`, `REDIS_URL`, `QDRANT_URL`, `LANGSMITH_API_KEY`, or `LANGFUSE_*` if running full backing services.)*

### 4. Set up Google OAuth (optional — only needed when `DEMO_MODE=false`)
1. Go to [Google Cloud Console](https://console.cloud.google.com).
2. Create a project and enable **Gmail API** and **Google Calendar API**.
3. Create an **OAuth 2.0 Client ID** (Desktop App).
4. Download the JSON, rename it to `credentials.json`, and place it in `auth/`.
5. On first real email/calendar call, approve the browser OAuth prompt to generate `auth/token.json`.

### 5. Run locally (FastAPI + Streamlit)
```bash
# Terminal 1 — FastAPI backend (uses local SQLite + in-memory cache fallback if Docker services aren't running)
uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Streamlit UI
streamlit run app.py
```
- **Streamlit UI**: [http://localhost:8501](http://localhost:8501)
- **FastAPI Swagger Docs**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

### 6. Or run the full 6-container stack with Docker Compose
```bash
docker compose up --build
```
Starts `api` (`:8000`), `ui` (`:8501`), `postgres` (`:5432`), `redis` (`:6379`), `qdrant` (`:6333`), and `langfuse` (`:3000`).

---

## 🧪 Testing, Linting & Evals

```bash
# Run Ruff linter
uv run ruff check .

# Run full offline unit + API + streaming + orchestrator test suite with coverage
uv run pytest --cov=core --cov=agents --cov=tools --cov=db --cov=api --cov-report=term-missing

# Optional: run live LLM routing benchmark against tests/evals_dataset.json (requires GROQ_API_KEY)
RUN_LIVE_EVALS=1 uv run pytest tests/test_evals.py -v
```

| Test File | Coverage |
|-----------|----------|
| `tests/test_api.py` | `/health`, Pydantic `422`, guardrail `400`, rate-limit `429`, `500` error logging, log filtering |
| `tests/test_orchestrator.py` | LangGraph single-agent & collaborative handoff, self-collab prevention, graph error handling |
| `tests/test_p1_wiring.py` | Manual mode bypass, Groq $\rightarrow$ Gemini error logging, Redis fallback, DB repository roundtrips |
| `tests/test_p2_streaming.py` | Single-call text streaming, JSON action buffering, `stream_graph` SSE events, `/chat/stream` |
| `tests/test_evals.py` | 20-query routing eval dataset schema/coverage + offline & optional live routing accuracy |
| `tests/test_guardrails.py` | Prompt injection, spam, length, email/date/time validators, OpenStreetMap mock checks |
| `tests/test_pydantic_schemas.py` | Strict schema validation for routing, email, calendar, travel, and chat contracts |
| `tests/test_tools.py` | Tool action JSON contracts and OpenStreetMap error/success parsing |

---

## 📁 Project Structure

```
Multi-Agent-Personal-Assistant/
├── .github/workflows/ci.yml      # GitHub Actions CI (uv + ruff + pytest coverage)
├── agents/
│   ├── base_agent.py             # Dual LLM failover, single-call streaming, action/error telemetry
│   ├── email_agent.py            # Gmail send/read + demo simulation
│   ├── research_agent.py         # Live web search synthesis + citations
│   ├── calendar_agent.py         # Google Calendar create/list + demo simulation
│   └── travel_agent.py           # OpenStreetMap lookup + itinerary planning
├── api/
│   └── main.py                   # FastAPI endpoints (/health, /chat, /chat/stream, /logs/*, /memory/*)
├── auth/
│   └── google_auth.py            # OAuth2 token management (local file + Streamlit secrets)
├── core/
│   ├── config.py                 # Pydantic BaseSettings (.env config)
│   ├── guardrails.py             # Injection, spam, length & format validators
│   ├── logger.py                 # Loguru dev/prod logging
│   ├── observability.py          # LangSmith & Langfuse tracing decorators
│   ├── orchestrator.py           # LangGraph StateGraph + async SSE stream_graph
│   ├── pydantic_schemas.py       # Strict Pydantic v2 API & tool action contracts
│   └── rate_limiter.py           # Session rate-limiter utilities
├── db/
│   ├── postgres.py               # SQLAlchemy Async models & repositories
│   ├── redis_client.py           # Redis hot memory & rate limit + in-memory fallback
│   └── qdrant_client.py          # Qdrant vector store + Gemini embeddings
├── tools/
│   ├── gmail_tool.py             # Gmail API v1 client
│   ├── calendar_tool.py          # Google Calendar API v3 client
│   ├── search_tool.py            # Tavily search + DuckDuckGo fallback
│   └── maps_tool.py              # OpenStreetMap Nominatim + Overpass client
├── tests/                        # 60 automated unit, integration, streaming & eval tests
├── app.py                        # Streamlit UI (Live SSE Chat + Logs Dashboard)
├── Dockerfile                    # Python 3.13 slim container for FastAPI
├── docker-compose.yml            # 6-service stack (api, ui, postgres, redis, qdrant, langfuse)
├── pyproject.toml                # Project dependencies, dev tools & Ruff config
└── requirements.txt              # Pip requirements
```

---

## 📄 License

MIT License — free to use, modify, and share.

---

## 🙋 Author

**Sanchit Yadav**  
[LinkedIn](https://www.linkedin.com/in/sanchit-yadav-26a849341/) • [GitHub](https://github.com/sanchit-yadav)
