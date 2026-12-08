# Architecture Decision Records (ADRs)

Concise records of major architectural decisions, alternatives evaluated, and operational trade-offs in **Multi-Agent Personal Assistant**.

---

## ADR-001: Hybrid Supabase Auth (JWKS + Guest Demo HMAC) Over Static Tokens Only

- **Context:** A live portfolio deployment must let recruiters try the app in one click without exposing personal data, while also supporting real persistent user accounts with email verification and password reset.
- **Decision:** Implement dual authentication in [core/auth.py](../core/auth.py) and [frontend/src/lib/supabase/](../frontend/src/lib/supabase/):
  1. **Supabase JWT verification** via cached asymmetric `PyJWKClient` (`RS256`–`EdDSA`) with optional `HS256` secret fallback and strict audience/issuer/claim checks.
  2. **Time-bounded HMAC guest demo tokens** issued by `POST /auth/demo`, signed with `APP_SECRET_KEY`, rate-limited per IP, and optionally gated by Cloudflare Turnstile.
- **Alternatives Considered:**
  - *Static bearer tokens (`USER_TOKENS`) only:* Unusable for self-serve public visitors.
  - *Database-backed custom password auth:* Reinvents email verification, password reset flows, and session rotation already handled cleanly by Supabase Auth.
- **Trade-offs:** Adds external dependency on Supabase Auth / JWKS reachability, mitigated by in-memory JWKS key caching (`SUPABASE_JWKS_CACHE_TTL_SECONDS`) and instant stateless guest demo fallback.

---

## ADR-002: Server-Side Human-in-the-Loop Approval Gate + Owner-Locked Live Tools

- **Context:** Connecting an LLM agent directly to Gmail send or Google Calendar write APIs exposes users to hallucinated parameters, duplicate retries, and indirect prompt injection inside fetched emails or web snippets.
- **Decision:**
  - Agents never execute side-effecting writes inside the LangGraph loop. `propose_send_email` and `propose_create_event` validate payloads with Pydantic v2 (`EmailSendAction`, `CalendarCreateAction`) and persist a `PendingAction` record (`PENDING_ACTION_TTL_MINUTES = 15`).
  - Execution happens strictly on explicit `POST /approvals/{action_id}/approve` with user ownership checks and `Idempotency-Key` deduplication.
  - Real Google API writes (`tools/gmail_tool.py`, `tools/calendar_tool.py`) require `DEMO_MODE=false`, `LIVE_TOOLS_ENABLED=true`, AND `user_id == OWNER_USER_ID` (enforced by `can_user_id_use_real_google_tools()`).
- **Alternatives Considered:**
  - *Client-side confirmation dialog only:* Easily bypassed by calling `/chat` directly; zero protection against network retries or API abuse.
  - *Allowing any signed-in user to connect OAuth tokens:* Requires multi-tenant OAuth token vaulting and Google verification review beyond single-owner scope.
- **Trade-offs:** Live Gmail/Calendar execution is scoped to the single workspace owner; every other user runs safely in `[DEMO]` preview mode with full end-to-end UX preserved.

---

## ADR-003: Dual-Provider LLM Failover (Groq + Gemini) with Circuit Breaker

- **Context:** Groq provides low-latency inference (`openai/gpt-oss-120b`), but during live benchmarks under `with_structured_output(RoutingDecision)`, Groq occasionally emitted `400 tool_use_failed` errors or transient rate-limit failures.
- **Decision:**
  - Route and generate primarily via Groq (`method=json_schema`, `strict=true`), wrapping calls in a thread-safe `Closed -> Open -> Half-Open` `CircuitBreaker` ([core/resilience.py](../core/resilience.py)) parameterized by `GROQ_CIRCUIT_FAILURE_THRESHOLD=3` and `GROQ_CIRCUIT_COOLDOWN_SECONDS=30.0`.
  - On Groq exception or open circuit, fail over transparently within the same request to Google `gemini-3.5-flash-lite` and emit provider/fallback telemetry to SSE streams, DB metrics, and Langfuse.
- **Alternatives Considered:**
  - *Single provider (`Groq` or `Gemini` only):* Single point of failure under provider outages or schema hiccups.
  - *Blind retry loops without circuit breaker:* Adds tail latency on every request during an active outage.
- **Trade-offs:** Cross-provider fallback increases per-request latency by ~1s when triggered and mixes two pricing tables (tracked separately per turn in `PricingSettings`).
- **Measured Verification (`2026-12-07` & `2026-12-08`, self-authored `n=110`):**
  - *Groq-primary (`openai/gpt-oss-120b`, `method=json_schema`, `strict=true`):* **99.09% (109/110)** across two runs (`avg_ms=2289`/`2812`, `p95_ms=4104`/`3933`, `0%` fallback, `0` `tool_use_failed`, `~$0.0116`/run) and **98.18% (108/110)** (`avg_ms=2203`, `0` fallbacks, `0` `tool_use_failed`) in official `RUN_LIVE_EVALS=1` pytest; pre-prompt-fix baseline was **92.73% (102/110)** x2.
  - *Gemini-only (`gemini-3.5-flash-lite`, circuit opened):* **98.18% (108/110)** on Run 1 (`avg_ms=3467`, `p95_ms=34576`, `~$0.0034`, `2` transient `429`/`503` errors) and **72.73% (80/110)** on Run 2 (`80/80` before hitting free-tier `500 RPD` cap on the final 30 queries).

---

## ADR-004: Rule-0 Zero-Hardcoding Configuration & CI Drift Detection

- **Context:** Multi-file agent systems frequently accumulate hidden magic timeouts, caps, model strings, and URLs across modules that silently drift from docs and production environments.
- **Decision:** Centralize every configurable knob in `Settings` ([core/config.py](../core/config.py)) with `_meta(...)` docs metadata, auto-generate [docs/CONFIGURATION.md](./CONFIGURATION.md) via `scripts.generate_config_docs`, and enforce AST checks (`scripts.check_hardcoding` + `frontend/scripts/check-frontend-hardcoding.mjs`) plus `--check` doc drift verification in CI.
- **Trade-offs:** Adding a new tuning knob takes an extra 30 seconds (`core/config.py` + regenerating docs), in exchange for zero silent drift across local dev, Docker Compose, Render, and Vercel.

---

## ADR-005: Tri-Tier Memory Isolation (PostgreSQL + Redis + Qdrant Keyword Indexes)

- **Context:** Multi-user conversational memory needs low-latency recent history, durable relational audit trails, and semantic retrieval — without cross-tenant leakage or Cloud Qdrant `400 Bad Request` errors on filtered queries.
- **Decision:**
  - **Hot cache:** Redis sliding window scoped per `user_id` + `session_id` (falling back to bounded LRU dicts in single-process dev when Redis is down).
  - **System of record:** PostgreSQL (via async SQLAlchemy + Alembic) storing `messages`, `pending_actions`, `action_logs`, `error_logs`, `sessions`, and `telemetry`, all indexed by `user_id`.
  - **Semantic long-term recall:** Qdrant `agent_memory_v2_gemini_emb2_768` (768d `gemini-embedding-2`) filtered strictly by `user_id`, with `PayloadSchemaType.KEYWORD` indexes on `user_id`, `agent`, and `session_id` ensured automatically at startup (`ensure_collection()`).
- **Trade-offs:** Maintaining three stores requires explicit cross-store cleanup logic (`DELETE /memory/{session_id}` and `DELETE /account` report per-store partial failures transparently rather than swallowing errors).
