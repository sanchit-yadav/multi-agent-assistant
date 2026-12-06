# Security Policy

## Supported Versions

| Version | Status | Notes |
|---|---|---|
| `2.1.x` (`main`) | Active support | Includes Supabase JWKS auth, RLS-compatible scoping, idempotent approvals, and automated Trivy/audit CI scans |
| `< 2.1.0` | Unsupported | Pre-production Streamlit prototype; upgrade to `main` |

---

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.

Instead:
1. Use GitHub's **Private Vulnerability Reporting** ("Security" tab -> "Report a vulnerability") on `sanchit-yadav/multi-agent-assistant`, **or**
2. Contact the maintainer via the repository profile links with `[SECURITY]` in the subject line.

Please include:
- Affected component or endpoint (e.g., `api/main.py`, `core/auth.py`, `frontend/`)
- Reproduction steps or proof-of-concept request
- Impact assessment (auth bypass, cross-user data leak, SSRF, XSS, etc.)

You can expect an acknowledgment within **48 hours** and a status update or remediation timeline within **5 business days**.

---

## Architecture & Security Controls

1. **Authentication & Tenant Isolation (`core/auth.py`, `db/postgres.py`, `db/qdrant_client.py`)**
   - Supports Supabase JWTs verified via cached JWKS (`RS256` / `ES256` / etc.) with optional `HS256` fallback and signed HMAC guest demo tokens (`APP_SECRET_KEY`).
   - Every persisted chat turn, `PendingAction`, Redis key, and Qdrant vector point carries a `user_id` derived exclusively from verified server-side credentials — never from client headers or body fields.
   - Startup `validate_runtime_security()` in `core/config.py` refuses weak `APP_SECRET_KEY`, default database credentials, or localhost-only Redis outside `APP_ENV=development|test`.

2. **Human-in-the-Loop Write Safety & Owner Lock**
   - `propose_send_email` and `propose_create_event` only create `PendingAction` records (15-minute default TTL).
   - Real execution occurs solely inside `POST /approvals/{action_id}/approve` after verifying ownership and idempotency keys (`Idempotency-Key` support).
   - Live Google Workspace writes require **all three** of: `DEMO_MODE=false`, `LIVE_TOOLS_ENABLED=true`, and `user_id == OWNER_USER_ID`.

3. **Prompt Injection Defense-in-Depth (`core/guardrails.py`, `agents/base_agent.py`, `agents/research_agent.py`)**
   - Retrieved vectors, inbox bodies, calendar descriptions, web search snippets, and prior agent handoffs are framed in `<untrusted_*>` XML tags inside user/tool context, never `SystemMessage`.
   - Regex input filters in `core/guardrails.py` are strictly a low-noise pre-filter — never a security boundary.
   - Research citations pass through `_enforce_citations` / `IncrementalCitationFilter` to strip hallucinated or injected URLs not present in search results.
   - Tool inputs are validated by strict Pydantic v2 models (`core/pydantic_schemas.py`).

4. **Abuse Prevention & Privacy (`core/config.py`, `core/rate_limit.py`)**
   - Sliding-window per-user rate limits, daily app/user LLM & search caps, concurrent SSE stream limits (`MAX_CONCURRENT_STREAMS_PER_USER`), optional Cloudflare Turnstile CAPTCHA verification, and PII redaction (`redact_pii`) in structured logs and error telemetry.
   - User-initiated `GET /account/export` and `DELETE /account` erase data across PostgreSQL/SQLite, Redis, Qdrant, and Supabase Auth.

5. **Automated CI Verification (`.github/workflows/ci.yml`)**
   - `pip-audit` (Python dependencies), `npm audit --omit=dev --audit-level=high` (Next.js dependencies), `trivy` filesystem & Docker image vulnerability/secret scanning (`CRITICAL,HIGH`), plus Rule-0 AST zero-hardcoding and frontend secret-leak checks (`npm run check:secrets`).
