# Portfolio, Resume & Interview Prep Kit

> Grounded strictly in verified repository capabilities and measured outputs (`main` + `feat/phase8-evals-docs-resume`).

---

## 2-Sentence Project Pitch

Built and deployed a production **multi-agent AI personal assistant** using **LangGraph**, **FastAPI (SSE)**, and **Next.js 16** with **Groq -> Gemini circuit-breaker failover**, **Supabase Auth**, **PostgreSQL**, **Redis**, and **Qdrant** vector memory. Designed around strict multi-tenant isolation and safety: untrusted-data XML delimiters, citation URL verification, and server-side human-in-the-loop approval gates with idempotent execution.

---

## Resume Bullet Points (Pick 3–5)

- **Architected & shipped a full-stack LangGraph multi-agent platform** (`Next.js 16` on Vercel + `FastAPI` Docker on Render) orchestrating `4` domain agents (`Email`, `Research`, `Calendar`, `Travel`) across single-agent `auto` routing and two-step `collaborate` handoffs with real-time SSE token streaming.
- **Engineered dual-provider LLM resilience** pairing primary `Groq` (`openai/gpt-oss-120b` JSON-schema structured router) with automatic `Gemini` (`gemini-3.5-flash-lite`) fallback inside a thread-safe `Closed -> Open -> Half-Open` circuit breaker (`GROQ_CIRCUIT_FAILURE_THRESHOLD=3`), sustaining **95%** (`19/20`, `729 ms` avg) on primary Groq and **95.5%** (`105/110`) across the expanded 110-query corpus during live `401` Groq circuit-breaker failover.
- **Implemented server-side security & tenant isolation** using `Supabase` asymmetric JWKS authentication, signed HMAC guest demo sessions, `Qdrant` `user_id` keyword-indexed vector filtering, `PostgreSQL/Alembic` audit logs with PII redaction, and owner-locked (`OWNER_USER_ID`) human-in-the-loop approval gates with `Idempotency-Key` deduplication.
- **Automated quality & DevSecOps gates** via a **110-query evaluation corpus** (covering multi-step, ambiguous, prompt-injection, and 6 non-English queries), **81.41%** backend test coverage (`165` passing deterministic unit/API/eval tests), Next.js ESLint/TypeScript/Vitest checks, AST zero-hardcoding enforcement (`Rule-0`), and `Trivy` + `pip-audit` + `npm audit` CI scans.
- **Designed full data-lifecycle compliance** supporting one-click guest onboarding (`POST /auth/demo`), sliding-window Redis rate limits and daily token/call budgets, and cross-store export/erasure (`GET /account/export`, `DELETE /account` across Postgres, Redis, Qdrant, and Supabase Auth).

---

## 60-Second Live Demo Walkthrough

1. **0:00–0:10 — Context & Live App:** Open `https://multi-agent-assistant-omega.vercel.app`. Explain the split architecture: Next.js 16 on Vercel talking to FastAPI Docker on Render backed by Supabase PostgreSQL, Upstash Redis TLS, and Qdrant Cloud. Click **Try Guest Demo** (`POST /auth/demo`).
2. **0:10–0:25 — Streaming & Citations (`Research`):** Ask a question requiring web sources. Highlight the `Auto-Route` decision badge, low-latency SSE streaming, and real-time URL verification stripping any link not grounded in Tavily/DuckDuckGo tool outputs.
3. **0:25–0:40 — Multi-Agent Collaborate & Approval Gate:** Switch to `Collaborate` mode (`Research -> Email` or `Travel -> Calendar`). Show Step-1 passing inside `<untrusted_prior_agent_output>` to Step-2, ending in a `[DEMO]` Pending Approval preview card — proving no real email/event fires without server-side approval and `OWNER_USER_ID`.
4. **0:40–0:55 — Observability & Safety Dashboard (`/dashboard`):** Open the dashboard to show per-agent token/USD cost estimation, provider attribution (`groq` vs `gemini` fallback), PII-redacted logs, and daily usage caps.
5. **0:55–1:00 — Privacy & Deletion:** Show `DELETE /account` / memory deletion wiping user-scoped Postgres rows, Redis keys, and Qdrant vectors cleanly.

---

## Tough Interview Questions & Honest Answers

### 1. Why did you add a circuit breaker in front of Groq, and what failed in practice?
During live routing benchmarks using LangChain `with_structured_output(RoutingDecision)`, Groq intermittently raised `400 tool_use_failed` on strict JSON tool formatting. Without failover, user requests failed abruptly. I built a thread-safe `CircuitBreaker` (`core/resilience.py`) with configurable `GROQ_CIRCUIT_FAILURE_THRESHOLD=3` and `30s` cooldown that falls back transparently within the request to `gemini-3.5-flash-lite` and logs fallback telemetry (`groq_fallbacks`, `fallback_used`) so we track latency/cost impact without breaking UX.

### 2. How do you defend against prompt injection when reading untrusted emails or web results?
Regex guardrails (`core/guardrails.py`) alone are trivially bypassable, so I explicitly treat them only as a low-noise pre-filter — never a security boundary. Real safety comes from structural separation:
1. All external text (inbox bodies, web snippets, calendar descriptions, Qdrant vectors, Step-1 handoffs) is wrapped in `<untrusted_*>` XML tags inside tool/user messages, never placed in `SystemMessage`.
2. Side-effecting tools (`propose_send_email`, `propose_create_event`) only validate arguments via Pydantic v2 and create `PendingAction` drafts; real execution requires explicit user click (`POST /approvals/{id}/approve`) AND `user_id == OWNER_USER_ID`.
3. Research URLs are stripped by `IncrementalCitationFilter` / `_enforce_citations` unless present verbatim in returned search results.

### 3. What production bug did you hit when deploying Qdrant Cloud, and how did you fix it?
In-memory/local Qdrant lets you filter on arbitrary payload fields, whereas Qdrant Cloud rejects `Filter(FieldCondition(key="user_id"))` with `400 Bad Request: Index required but not found for "user_id"`. Every semantic recall query failed in Render prod logs until we added `create_payload_index(field_schema=PayloadSchemaType.KEYWORD)` for `user_id`, `agent`, and `session_id` inside `ensure_collection()` (`db/qdrant_client.py`) at startup — and also stripped trailing slashes in `CORS_ORIGINS` (`core/config.py`) after live Vercel->Render browser preflight checks revealed trailing-slash mismatches.

### 4. How do you enforce multi-tenant isolation across three different databases?
The server derives `user_id` strictly from verified Supabase JWT `sub` claims (verified via cached asymmetric JWKS) or server-signed HMAC guest tokens — client payloads never choose `user_id`. Every PostgreSQL table row carries `user_id` (plus migration of pre-Phase-2 rows to `__legacy_unowned__`), Redis keys are namespaced per `user_id`, Qdrant vectors filter strictly on `user_id`, and `DELETE /memory/{session_id}` / `DELETE /account` execute across all three stores plus Supabase Auth while reporting partial failures explicitly instead of silently ignoring errors.

### 5. Why use both offline mocked evals and opt-in live evals instead of running live LLMs in CI?
Running 110+ LLM calls on every PR commit burns quota, introduces provider flakiness into CI, and exposes API secrets on forks. So CI runs deterministic unit, schema, approval-gate, citation-filter, and prompt-injection tests on every commit (`>=80%` coverage gate), while live routing/agent evals (`RUN_LIVE_EVALS=1`) run cleanly via manual `workflow_dispatch` using repository secrets and enforce configurable `EVAL_*` thresholds in `core/config.py`.

---

## LinkedIn Launch Post Draft

> I just shipped **Multi-Agent Personal Assistant v2.1** — a production full-stack LangGraph + FastAPI + Next.js 16 AI system, now live!
>
> Live Demo (1-click Guest Mode): https://multi-agent-assistant-omega.vercel.app
> GitHub: https://github.com/sanchit-yadav/multi-agent-assistant
>
> Key engineering problems solved beyond the "happy-path demo":
> - **Dual-Provider Resilience:** Groq primary inference (`openai/gpt-oss-120b`) + Gemini fallback protected by a Closed/Open/Half-Open circuit breaker
> - **Safe Tool Execution:** Pydantic-validated `PendingAction` previews (`15 min` TTL) with idempotent `POST /approvals/{id}/approve` gates & single-owner live OAuth isolation
> - **Prompt-Injection Defense-in-Depth:** `<untrusted_*>` XML data framing + streaming citation URL verification (`IncrementalCitationFilter`)
> - **Multi-Tenant Memory & Privacy:** Supabase Auth (JWKS), PostgreSQL + Alembic, Upstash Redis TLS, Qdrant keyword-indexed vectors, PII-redacted audit logs, and full `DELETE /account` erasure
> - **DevSecOps:** 110-case eval corpus, `81%+` backend test coverage, Next.js CI checks, Rule-0 zero-hardcoding AST enforcement, `pip-audit`, `npm audit`, and `Trivy` scans
>
> Feedback, architecture critiques, and PRs are very welcome!
> #AI #LangGraph #FastAPI #NextJS #LLMOps #SoftwareEngineering
