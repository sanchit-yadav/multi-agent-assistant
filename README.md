# Multi-Agent Personal Assistant

Production multi-agent AI assistant built with **LangGraph**, **FastAPI**, **Next.js 16**, **Supabase Auth & PostgreSQL**, **Redis**, **Qdrant**, and dual-provider **Groq -> Gemini** failover with human-in-the-loop approvals.

- **Live Web App:** <https://multi-agent-assistant-omega.vercel.app>
- **Live API & OpenAPI Docs:** <https://multi-agent-assistant-api.onrender.com/docs>
- **API Readiness Probe:** <https://multi-agent-assistant-api.onrender.com/health/ready>

---

## Highlights

- **4 Specialized Agents + 2 Orchestration Modes:** `Auto-Route`, `Collaborate` (2-step untrusted handoff pipeline), `Email` (Gmail), `Research` (Tavily -> DuckDuckGo + URL verification), `Calendar` (timezone-aware Google Calendar), and `Travel` (OpenStreetMap Nominatim + Overpass).
- **Dual-Provider Resilience:** Primary `groq` (`openai/gpt-oss-120b` JSON-schema structured router) with a thread-safe `Closed -> Open -> Half-Open` circuit breaker and transparent fallback to `gemini` (`gemini-3.5-flash-lite`).
- **Human-in-the-Loop Approval Gate:** `propose_send_email` and `propose_create_event` never execute inside agent turns; they stage typed `PendingAction` previews (`15 min` TTL) executed solely via `POST /approvals/{action_id}/approve` with `Idempotency-Key` support.
- **Multi-Tenant Auth & Owner Isolation:** Supabase JWT verification via cached JWKS (`RS256`–`EdDSA`) + `HS256` fallback, signed HMAC guest demo sessions (`POST /auth/demo`), optional Cloudflare Turnstile verification, and live Google Workspace writes locked strictly to `OWNER_USER_ID` (all other users stay safely in `[DEMO]` mode).
- **Tri-Tier Scoped Memory:** PostgreSQL (async SQLAlchemy + Alembic) system of record, Redis hot sliding window + distributed rate limits (with bounded in-memory dev fallback), and Qdrant `768d` (`gemini-embedding-2`) vectors isolated by indexed `user_id` payloads.
- **Defense-in-Depth Guardrails:** Untrusted search/inbox/calendar/handoff payloads wrapped in `<untrusted_*>` XML delimiters, incremental URL verification (`_enforce_citations` / `IncrementalCitationFilter`), PII log redaction (`redact_pii`), and `GET /account/export` + `DELETE /account`.
- **Zero-Hardcoding Config (`Rule-0`):** Every tunable setting lives in typed Pydantic `Settings` ([core/config.py](./core/config.py)), enforced in CI by AST checks and automated doc sync ([docs/CONFIGURATION.md](./docs/CONFIGURATION.md)).

---

## Demo Previews

| Landing, Guest Demo & Live Research Streaming (`2.01 MB`) | Sign-Up, Collaborate Flow & Email Approval Gate (`0.86 MB`) |
|---|---|
| ![Landing & Research Streaming Demo](./Demo/01-landing-and-search.gif) | ![Sign-Up & Email Approval Demo](./Demo/02-signup-and-email.gif) |

---

## System Architecture

```mermaid
flowchart LR
    U[Browser / Next.js 16 App<br/>Vercel] -->|HTTPS + JWT / Demo HMAC| API[FastAPI SSE & REST API<br/>Render Docker]
    U -->|Supabase SSR Auth| SB[(Supabase Auth)]

    subgraph Orchestration["LangGraph Orchestrator (core/orchestrator.py)"]
        R[JSON-Schema Router] -->|Circuit Breaker<br/>Groq -> Gemini| A1[Email / Research / Calendar / Travel]
        A1 -->|Untrusted XML Handoff| A2[Step-2 Collaborate Agent]
    end

    API --> Orchestration
    API -->|Messages, Logs, PendingActions| PG[(PostgreSQL / Alembic)]
    API -->|Hot Window, Rate Limits, Streams| RD[(Upstash Redis TLS)]
    Orchestration -->|Scoped 768d Vectors| QD[(Qdrant Cloud)]
    API -.->|Optional Traces & Errors| OBS[Langfuse / LangSmith / Sentry]
```

---

## Evaluation & Verification Status

We separate **offline deterministic checks** (mocked LLMs, run in every CI build) from **live paid LLM evals** (`RUN_LIVE_EVALS=1`). Routing benchmarks use our **self-authored 110-query dataset** ([tests/evals_dataset.json](tests/evals_dataset.json)); a blind 30-query human-labeling sample ([tests/human_label_sample_30.json](tests/human_label_sample_30.json)) and Cohen's kappa scorer (`uv run python -m scripts.eval_human_labels --score`) are included pending manual annotation:

| Suite | Scope | Mode / Model | Latest Observed Result |
|---|---|---|---|
| **Backend Unit, API & Eval Regression** | Config/Rule-0, auth, security, API, SSE, DB/Qdrant, schemas, citations, human-label scorer, 110-case eval corpus | Deterministic / Mocked LLM | **169 passed, 8 skipped**; **81.47%** statement coverage (`core`, `agents`, `tools`, `db`, `api`) |
| **Eval Corpus Coverage** | Self-authored `tests/evals_dataset.json` (`email`, `research`, `calendar`, `travel`, `multi_step`, `ambiguous`, `adversarial`, 6 non-English languages) | Deterministic Schema + Filter | **110 labeled queries** (threshold `>= 100`) |
| **Frontend Checks (`frontend/`)** | ESLint, `tsc --noEmit`, Rule-0 AST check, Vitest unit tests, Playwright Chromium E2E, Next.js build, secret-leak scan | Deterministic / Mocked Backend | Passed ESLint, TypeScript, Rule-0 (`23` files), Vitest (`9/9`), Playwright E2E (`3/3`), bundle secret scan (`31` files, `0` leaked) |
| **Security Audits** | `pip-audit`, `npm audit --omit=dev --audit-level=high`, `trivy` fs + secret scan (`CRITICAL,HIGH`) | Automated Scanner | Configured in CI (`CRITICAL,HIGH`, `exit-code: 1`) |
| **Live Groq-Primary Routing + Tools (`2026-12-07` & `2026-12-08`)** | Self-authored `110`-query routing + Email/Calendar/Research live suite | Real Groq (`openai/gpt-oss-120b`) | **99.09% (109/110)** on two `2026-12-07` runs (`avg_ms=2289`/`2812`, `p95_ms=4104`/`3933`, `fallback=0%`, `tool_use_failed=0`, `~$0.0116`/run); **98.18% (108/110)** (`avg_ms=2203`, `0` fallbacks, `0` `tool_use_failed`) + live Email (`757 ms`), Calendar (`3483 ms`), Research (`2635 ms`) tools passed on `2026-12-08` `RUN_LIVE_EVALS=1` (`21 passed`); pre-prompt-fix Groq baseline was **92.73% (102/110)** x2 |
| **Live Gemini-Only Routing (`2026-12-07`)** | Self-authored `110`-query routing with Groq circuit opened | Real Gemini (`gemini-3.5-flash-lite`) | Post-fix Run 1: **98.18% (108/110)** (`avg_ms=3467`, `p95_ms=34576`, `~$0.0034`, `2` transient `429`/`503` HTTP errors); Post-fix Run 2: **72.73% (80/110)** (`80/80` completed before hitting free-tier `500 RPD` cap on last 30 queries); pre-fix runs: **97.27% (107/110)** and **99.09% (109/110)** (`3` and `1` `503 UNAVAILABLE` spikes) |

> **What eval numbers measure — and what they do not:** Offline tests verify deterministic schemas, approval gates, citation stripping, and regex pre-filters against mocked LLMs. Live routing evals measure single-turn route agreement against our **self-authored** `110`-query dataset and `[DEMO]` tool-argument smoke checks; they do not guarantee zero misroutes on unseen phrasing, live Google OAuth side effects, or independent human-rater agreement until `tests/human_label_sample_30.json` is scored.

> Live production stack (`https://multi-agent-assistant-omega.vercel.app` + `https://multi-agent-assistant-api.onrender.com`) has been verified end-to-end via `/health/ready` (`postgres`, `redis`, `qdrant` all `ok`), `POST /auth/demo`, browser streaming, and `DELETE /account`.

---

## Tech Stack

| Layer | Technology |
|---|---|
| **Frontend** | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4, `@supabase/ssr`, Vitest, Zod |
| **Backend API** | FastAPI, Pydantic v2, Uvicorn, SSE Streaming, Structured JSON Logging |
| **Orchestration & LLMs** | LangGraph, LangChain, Groq (`openai/gpt-oss-120b`), Google GenAI (`gemini-3.5-flash-lite`, `gemini-embedding-2`) |
| **Data & Memory** | PostgreSQL 16 (async SQLAlchemy + Alembic), Upstash Redis (TLS), Qdrant Cloud |
| **External Tools** | Tavily Search, DuckDuckGo fallback, Gmail & Google Calendar APIs, OpenStreetMap Nominatim & Overpass |
| **Observability & Security** | Langfuse v4, LangSmith, Sentry, Cloudflare Turnstile, Trivy, `pip-audit`, `npm audit`, Ruff |
| **Hosting & CI/CD** | Vercel (Frontend), Render Docker (Backend), GitHub Actions (CI + gated `workflow_dispatch` Deploy) |

---

## Quick Start (Local Development)

### 1. Backend (FastAPI + Python 3.13 + `uv`)

```bash
git clone https://github.com/sanchit-yadav/multi-agent-assistant.git
cd multi-agent-assistant
uv sync --frozen
cp .env.example .env
# Add GROQ_API_KEY, GEMINI_API_KEY, and TAVILY_API_KEY in .env (DEMO_MODE="true" works safely offline/guest)
uv run alembic upgrade head
uv run python -m core.doctor
uv run uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Frontend (Next.js 16 + Node 24)

```bash
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

Open `http://localhost:3000` (API Swagger docs at `http://127.0.0.1:8000/docs`).

### 3. Full Stack via Docker Compose

```bash
# Ensure APP_SECRET_KEY, POSTGRES_PASSWORD, and API keys are set in .env
docker compose up --build
```

Run the automated full-stack smoke check against running containers or live URLs:

```bash
uv run python -m scripts.e2e_fullstack_smoke --api-url http://127.0.0.1:8000 --web-url http://127.0.0.1:3000
```

---

## Known Limitations & Operational Scope

- **Single-Owner Google OAuth Scope:** Live Gmail and Google Calendar writes require `DEMO_MODE=false`, `LIVE_TOOLS_ENABLED=true`, and `user_id == OWNER_USER_ID`. All public/guest sessions run cleanly in `[DEMO]` preview mode.
- **Guardrail Scope:** Regex prompt-injection filtering (`core/guardrails.py`) is only a lightweight pre-filter and not a standalone security boundary; real defense-in-depth relies on `<untrusted_*>` XML framing, Pydantic argument validation, approval gates, and search citation stripping (`_enforce_citations` / `IncrementalCitationFilter`).
- **Free-Tier Hosting & Quotas:** Hosted free-tier APIs (e.g., Render) may take up to ~50s to wake from idle sleep (`LandingPageClient` includes a retry banner), and Gemini free-tier routing enforces a `500 RPD` cap when handling high-volume bursts.
- **Self-Authored Evaluation Corpus:** The `110`-query routing benchmark ([tests/evals_dataset.json](./tests/evals_dataset.json)) is self-authored; independent human inter-rater scoring (`tests/human_label_sample_30.json`) is ready via `scripts/eval_human_labels.py --score` pending manual annotation.

---

## Documentation Index

| Document | Purpose |
|---|---|
| [docs/ADR.md](./docs/ADR.md) | Architecture Decision Records (Auth, Approvals, Failover, Rule-0 Config, Tri-Tier Memory) |
| [docs/CONFIGURATION.md](./docs/CONFIGURATION.md) | Auto-generated reference of every backend environment variable |
| [docs/DEPLOYMENT.md](./docs/DEPLOYMENT.md) | Vercel, Render, Supabase, Upstash, Qdrant Cloud, and GitHub CI/CD deploy guide |
| [docs/RUNBOOK.md](./docs/RUNBOOK.md) | Incident response, secret rotation, kill switches, backup & restore procedures |
| [docs/SETUP_SUPABASE.md](./docs/SETUP_SUPABASE.md) | Step-by-step Supabase Auth, SMTP, JWKS, and redirect URL setup |
| [docs/DEMO_SCRIPT.md](./docs/DEMO_SCRIPT.md) | Live Next.js recording shot list & `< 2.5 MB` compression helper (`scripts/compress_demo.py`) |
| [docs/PRIVACY.md](./docs/PRIVACY.md) & [docs/TERMS.md](./docs/TERMS.md) | Data retention, account deletion guarantees, and usage terms |
| [SECURITY.md](./SECURITY.md) | Threat model, security controls, and vulnerability disclosure policy |
| [CONTRIBUTING.md](./CONTRIBUTING.md) | Development workflow, Rule-0 checks, and pre-PR verification commands |
| [CHANGELOG.md](./CHANGELOG.md) | Release history and key fixes |

---

## License

MIT License — see [LICENSE](./LICENSE).

## Author

**Sanchit Yadav** — [GitHub](https://github.com/sanchit-yadav) • [LinkedIn](https://www.linkedin.com/in/sanchit-yadav-26a849341/)
