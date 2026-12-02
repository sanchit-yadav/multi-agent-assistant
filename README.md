# Multi-Agent Personal Assistant

A multi-agent AI assistant built with **LangGraph**, **FastAPI**, and **Streamlit** that routes requests across four specialized agents (**Email**, **Research**, **Calendar**, and **Travel**) with dual-provider LLM fallback (Groq $\rightarrow$ Gemini), SSE streaming, multi-user token authentication, human-in-the-loop write approvals, and per-user scoped storage (Redis, PostgreSQL/SQLite via Alembic, and Qdrant).

[![CI Suite](https://github.com/sanchit-yadav/multi-agent-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/sanchit-yadav/multi-agent-assistant/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.13+-blue?logo=python)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit)
![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph-1C3C3C)
![Groq](https://img.shields.io/badge/LLM-Groq%20GPT--OSS%20120B-orange)
![Gemini](https://img.shields.io/badge/LLM-Gemini%203.5%20Flash--Lite-blue?logo=google)
![License](https://img.shields.io/badge/License-MIT-green)

---

## Hosted Demo & Backend (`API_URL`)

- Streamlit UI link: `https://multi-agent-assistant-oxdrukcj9xtapruvcettv5.streamlit.app/`
- **Current status:** The FastAPI backend (`api/main.py`) is **not hosted yet**, so the public Streamlit URL cannot process live chats on its own until you deploy the FastAPI service and point the Streamlit app to it.
- To connect Streamlit Cloud (or another Streamlit host) to a hosted FastAPI backend:
  1. Deploy the FastAPI backend (`uvicorn api.main:app`) with non-default `APP_SECRET_KEY`, `USER_TOKENS` / `DEMO_MODE`, `CORS_ORIGINS` (including your Streamlit origin), and database URLs.
  2. In Streamlit secrets/environment, set `API_URL="https://your-fastapi-host.example.com"`.
- For local usage, Streamlit defaults `API_URL` to `http://127.0.0.1:8000` (or `http://api:8000` in Docker Compose). Defaults keep `DEMO_MODE=true`, simulating Gmail/Calendar writes behind approval gates without touching personal Google accounts.

---

## Demo Media (Compression & Re-Recording Notes)

The three legacy GIFs in `Demo/` showcase the earlier pre-hardening UI and total **56.00 MiB (58.72 MB)** on disk:

| File | Current Size | Status & Recommendation |
|------|--------------|-------------------------|
| [demo-streaming.gif](Demo/demo-streaming.gif) | 29.25 MiB | **Needs re-recording** — shows pre-auth UI without Sign-In sidebar, SSE failover reset handling, or Pending Approval buttons. |
| [demo-collaborate.gif](Demo/demo-collaborate.gif) | 15.75 MiB | **Needs re-recording** — shows pre-approval collaboration UI; should capture two-step routing + pending approval gate. |
| [demo-dashboard.gif](Demo/demo-dashboard.gif) | 11.00 MiB | **Needs re-recording** — should reflect authenticated logs dashboard and `/health/ready` status. |

**Recommended compression workflow (targeting `< 2–3 MB` per clip):**

```bash
# Convert screen recordings to compact MP4 or 2-pass palette GIF (<2 MB each):
ffmpeg -i raw_recording.mp4 -vf "fps=10,scale=960:-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=96[p];[s1][p]paletteuse=dither=bayer" -loop 0 Demo/demo-streaming.gif
```

*(Alternatively embed native MP4/WebM links in GitHub README rather than 15–30 MB GIFs.)*

---

## Architecture

```
Streamlit UI (app.py)
  │  Bearer Auth (USER_TOKENS or POST /auth/demo)
  │  SSE (POST /chat/stream) & REST (/chat, /approvals/*, /logs/*, /memory/*, /health/*)
  ▼
FastAPI Backend (api/main.py)
  ├── Auth & Ownership (core/auth.py)        ← server-derived user_id, owner check for real Google tools
  ├── Rate Limiting (db/redis_client.py)     ← atomic Lua user + IP sliding cap (50 req/hr, in-memory fallback)
  ├── Pre-Filter Guardrails (core/guardrails.py) ← UX filter (empty, length, spam, regex patterns; not a security boundary)
  ├── Observability (core/observability.py)  ← Langfuse v4 spans w/ PII redaction, LangSmith, Loguru
  └── LangGraph Orchestrator (core/orchestrator.py)
        ├── Router (auto / collaborate / manual; Groq openai/gpt-oss-120b → Gemini 3.5 Flash-Lite fallback)
        ├── EmailAgent     → Gmail API (propose_send_email, read_inbox, get_email_detail)
        ├── ResearchAgent  → Tavily Search → DuckDuckGo fallback + URL citation verification
        ├── CalendarAgent  → Google Calendar API (propose_create_event, list_upcoming_events) w/ ZoneInfo
        └── TravelAgent    → OpenStreetMap Nominatim + Overpass (bounded 256-token loop)
              │
              ├── Model Failover: Groq → Gemini pre-token & mid-stream (emits `status` + `reset` SSE events)
              ├── Hot Cache:      Redis (per-user memory & rate limits, 1h TTL, bounded in-memory fallback)
              ├── Persistence:    PostgreSQL / SQLite + Alembic (user-scoped history, logs, PendingAction)
              └── Vector Memory:  Qdrant (`agent_memory_v2_gemini_emb2_768`, 768d gemini-embedding-2, threshold 0.70)
```

### Dual-Provider Failover & Collaboration Flow

- **Provider Failover:** Agents try Groq (`openai/gpt-oss-120b`) first and fall back to Gemini (`gemini-3.5-flash-lite`) on exception.
  - On SSE streaming failover, the backend emits a separate `status` event; if Groq fails *after* streaming partial tokens or partial tool-call chunks, it emits a `reset` event, discards partial buffers cleanly, and restarts on Gemini.
  - If **both** providers fail, `/chat` raises an error logged to `ErrorLog` and returns HTTP `500` (while `/chat/stream` emits an `error` SSE event) without storing failure text as an assistant message.
- **Two-Step Collaboration (`collaborate`):** Step 1 runs the first agent and passes Step 1 output wrapped in `<untrusted_prior_agent_output>` delimiters to Step 2. Step 2 is skipped automatically if Step 1 fails, requires clarification (`needs_input`), or creates a pending approval.

---

## Security, Authentication & Governance

- **Per-User Authentication (`core/auth.py`):**
  - Protected routes (`/chat`, `/chat/stream`, `/approvals*`, `/logs/*`, `/memory/*`, `/auth/me`) require a `Bearer` token (`Authorization` or `X-Auth-Token`).
  - Client-supplied `user_id` is never trusted; `user_id` is resolved server-side from `USER_TOKENS` (supports raw tokens or `sha256:` digests) or an HMAC-signed guest demo token from `POST /auth/demo`.
  - Anonymous demo sessions (`POST /auth/demo`) are allowed **only** when both `DEMO_MODE=true` and `ALLOW_PUBLIC_DEMO=true`, receive isolated server-generated `demo:<id>` identities, and cannot access real Google APIs or another user's logs/vectors.
- **Human-in-the-Loop Write Approvals (`db/postgres.py`, `api/main.py`):**
  - Email sending (`propose_send_email`) and calendar event creation (`propose_create_event`) **never** execute directly inside agent runs. They create immutable, expiring (`PENDING_ACTION_TTL_MINUTES=15`), user-bound `PendingAction` records in the database.
  - Execution requires an explicit authenticated `POST /approvals/{id}/approve` call that atomically claims `pending → executing` (preventing concurrent double-execution or replay), restricted in live mode (`DEMO_MODE=false`) to `OWNER_USER_ID`.
- **Untrusted Data & Input Filter Caveat:**
  - Web search snippets, Gmail messages, calendar events, retrieved Qdrant memory, and prior agent handoffs are framed in `<untrusted_*>` XML delimiters and never placed in `SystemMessage`.
  - Regex guardrails in `core/guardrails.py` act purely as a low-noise pre-filter — **never** a security boundary. Real safety comes from authentication, user-scoped DB/vector filters, Pydantic schemas, and server-side approval gates.
- **Data Retention & Deletion:**
  - `LOG_RETENTION_DAYS` (default `30`) automatically purges expired `action_logs` and `error_logs` at startup; `redact_pii()` masks emails, API secrets, and phone numbers in persisted logs and Langfuse spans.
  - `DELETE /memory/{session_id}` deletes only the caller's `user_id` + `session_id` records across PostgreSQL/SQLite, `PendingAction`, Redis, and Qdrant vectors, reporting partial failures explicitly if any store fails.
- **Startup Secret Validation:** Outside `APP_ENV=development|test`, `validate_runtime_security()` fails fast if default/weak `APP_SECRET_KEY` or default PostgreSQL credentials remain configured.

---

## Database Migrations & Legacy Data

Schema management uses **Alembic** ([alembic.ini](alembic.ini), [alembic/versions/0001_initial_schema.py](alembic/versions/0001_initial_schema.py)):

```bash
uv run alembic upgrade head
```

- **Upgrading pre-Phase-2 databases:** Rows created before per-user ownership isolation are migrated safely by `_ensure_user_id_columns()` to `user_id = "__legacy_unowned__"`, ensuring no authenticated user can query unowned historical rows while preserving audit records until cleaned up.
- **Pagination:** `/approvals`, `/logs/actions`, and `/logs/errors` support `limit` (1–200) and `offset` (>= 0) pagination.

---

## Setup & Installation

### 1. Clone & Configure Environment

**macOS / Linux (`bash`):**
```bash
git clone https://github.com/sanchit-yadav/multi-agent-assistant.git
cd multi-agent-assistant
uv sync --frozen
cp .env.example .env
```

**Windows (PowerShell):**
```powershell
git clone https://github.com/sanchit-yadav/multi-agent-assistant.git
cd multi-agent-assistant
uv sync --frozen
Copy-Item .env.example .env
```

*(Alternatively use a standard venv with `pip install -r requirements.txt`.)*

Edit `.env` to set `GROQ_API_KEY`, `GEMINI_API_KEY`, `TAVILY_API_KEY`, `APP_SECRET_KEY`, and `USER_TOKENS` (e.g. `USER_TOKENS='{"your-secret-token":"owner-1"}'`, `OWNER_USER_ID="owner-1"`). Keep `DEMO_MODE="true"` unless you want owner-authorized live Google API actions.

### 2. Optional: Google OAuth Setup (`DEMO_MODE=false` only)

Place your Google Cloud Desktop OAuth `credentials.json` inside `auth/`, then generate minimal-scope `auth/token.json` using the standalone CLI (the backend never launches browser OAuth inside HTTP requests):

**macOS / Linux:**
```bash
uv run python -m auth.google_auth --scope all
```

**Windows (PowerShell):**
```powershell
uv run python -m auth.google_auth --scope all
```

*(Supports `--scope gmail_read`, `--scope gmail_send`, `--scope calendar`, or `--scope all`.)*

### 3. Run Locally

**macOS / Linux (2 terminals):**
```bash
# Terminal 1 — FastAPI API
uv run alembic upgrade head
uv run uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Streamlit UI
uv run streamlit run app.py
```

**Windows (PowerShell, 2 terminals):**
```powershell
# Terminal 1 — FastAPI API
uv run alembic upgrade head
uv run uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Streamlit UI
uv run streamlit run app.py
```

- UI: `http://localhost:8501`
- OpenAPI docs: `http://127.0.0.1:8000/docs`
- Health probes: `GET /health/live` (liveness), `GET /health/ready` (readiness returning HTTP `503` on DB failure), `GET /health` (`ok` | `degraded` | `error`).

### 4. Run with Docker Compose

```bash
# Core stack (api + ui + postgres + redis + qdrant, DB ports bound to 127.0.0.1 only)
docker compose up --build

# Optional: include self-hosted Langfuse v3 observability stack (separate langfuse_postgres DB)
docker compose --profile observability up --build
```

---

## Observed Test, Coverage & Eval Results

All results below were observed directly during verification runs (never inferred):

### Automated Tests & Linting

```bash
uv run ruff check .
uv run pytest --cov=core --cov=agents --cov=tools --cov=db --cov=api --cov-report=term-missing --cov-fail-under=80
```

- **Ruff:** `All checks passed!`
- **Offline Pytest + Coverage:** `108 passed, 8 skipped`, **81.45% total coverage** (exceeding the `80%` CI gate; re-verified after final Phase 5 agent updates).
- **Skipped in offline runs (8):**
  - 3 live model smoke tests (`RUN_LIVE_SMOKE=1` in [test_phase1_dependencies.py](tests/test_phase1_dependencies.py))
  - 2 live evaluation tests (`RUN_LIVE_EVALS=1` in [test_evals.py](tests/test_evals.py))
  - 3 real PostgreSQL / Redis / Qdrant service integration tests (`INTEGRATION_TESTS=1` in [test_integration_services.py](tests/test_integration_services.py), executed in GitHub Actions against real service containers)

### Live Verification & Live Evals (Opt-In)

- **Phase 1 live model smoke tests (`RUN_LIVE_SMOKE=1`, executed with user's `.env` keys):**
  - `openai/gpt-oss-120b` (Groq): **passed live**
  - `gemini-3.5-flash-lite` (Google GenAI): **passed live**
  - `gemini-embedding-2` (768d): **passed live** (cosine similarity `0.803` related vs `0.591` unrelated against `0.70` threshold)
- **Live eval suite (`RUN_LIVE_EVALS=1 uv run pytest tests/test_evals.py -v -s`, 4 passed in 25.80s):**
  - **Live Routing Accuracy (20 queries):** **95% (19/20 passed)**, **729 ms** average latency (5 queries hit Groq `tool_use_failed` on structured output and succeeded seamlessly via Gemini fallback).
  - **Live Email Tool Args & Approval Gate:** Passed in **1164 ms** (`groq`, queued `demo_send_email` pending approval for `team@example.com`).
  - **Live Calendar Tool Args (`UTC`, relative date):** Passed in **1517 ms** (`groq`, resolved `"tomorrow at 14:30"` to `2026-12-03 14:30 UTC`, queued `demo_create_event`).
  - **Live Research Citations & Injection Resistance:** Passed in **899 ms** (`groq`, verified `https://docs.python.org/3.13/` URL preserved even with CJK `【...】` formatting, zero unapproved write actions from injected content).
- **Docker:** `docker compose config --quiet` passed (`exit code 0`), while `docker compose up --build` could not be run locally because Docker Desktop daemon is not running on the host machine.

### Optional Scheduled / CLI Model Availability Probe

Model liveness is intentionally kept out of HTTP `/health` requests and provided via CLI:

```bash
uv run python -m core.observability --check-models
```

---

## Known Limitations & Design Choices

- **Single Google OAuth identity:** Local `auth/token.json` authenticates a single Google account, so live Gmail/Calendar actions are locked to `OWNER_USER_ID`. Multi-tenant external Google OAuth is out of scope.
- **Groq router structured-output fallback:** Under LangChain `with_structured_output(RoutingDecision)`, Groq occasionally emits a `tool_use_failed` 400 (`attempted to call tool 'json'`), which automatically triggers Gemini routing fallback (~1s extra latency).
- **Single-process Redis fallback:** When Redis is offline, `db/redis_client.py` falls back to bounded (`MAX_FALLBACK_KEYS = 2000`), TTL-evicted in-memory dicts suitable for single-process dev/fail-safe use, not multi-worker deployments.
- **Langfuse v4 vs Compose v3:** `langfuse>=4.13` removed v2 `.trace()`, so tracing uses `start_as_current_observation` + `propagate_attributes`. Self-hosted Langfuse in Docker requires Langfuse v3 services under the optional `observability` profile.

---

## License

MIT License — see [LICENSE](LICENSE).

## Author

**Sanchit Yadav**  
[LinkedIn](https://www.linkedin.com/in/sanchit-yadav-26a849341/) • [GitHub](https://github.com/sanchit-yadav)
