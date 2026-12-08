# Changelog

All notable changes to **Multi-Agent Personal Assistant** are documented in this file.

---

## [Unreleased]

### Changed
- Disambiguated `ROUTE_PROMPT` and `COLLABORATE_PROMPT` (`core/orchestrator.py`) between `travel` (coordinates, nearby places/dining, attractions, museums, itineraries) and `research` / `email` without modifying `tests/evals_dataset.json` labels.
- Added blind 30-query human-labeling generator and Cohen's kappa scorer (`scripts/eval_human_labels.py`, `tests/human_label_sample_30.json`).
- Updated `README.md` and `docs/ADR.md` to mark the `110`-query evaluation corpus explicitly as **self-authored** and report separated Groq-primary vs Gemini-only routing metrics (`2026-12-07` & `2026-12-08`), fallback rate, `tool_use_failed`, avg/p95 latency, and approximate USD cost.
- Added mocked Playwright browser E2E tests (`frontend/e2e/app.spec.ts`, `frontend/playwright.config.ts`), cold-start retry UX on the landing page, and Chromium E2E runs in `.github/workflows/ci.yml`.
- Replaced legacy demo recordings with compressed Next.js GIF walkthroughs (`Demo/01-landing-and-search.gif` at `2.01 MB` and `Demo/02-signup-and-email.gif` at `0.86 MB`) linked in `README.md` and updated `docs/DEMO_SCRIPT.md`.

---

## [2.1.0] - 2026-12-06

### Added
- **Production Next.js Frontend (`frontend/`):** Next.js 16 + TypeScript + Tailwind v4 web application with landing page, Supabase Auth SSR login & password reset (`/login`, `/auth/reset`), AI chat workspace with SSE token streaming (`/app`) and Operations Console drawer (approvals, quotas, metrics, logs, account export/deletion), plus `/privacy` & `/terms` pages.
- **Multi-Tenant Authentication & Privacy (`core/auth.py`, `api/main.py`):**
  - Supabase JWT verification via cached JWKS (`RS256`–`EdDSA`) with configurable `HS256` fallback and HMAC guest demo tokens (`POST /auth/demo`).
  - Owner-only isolation (`OWNER_USER_ID`) for live Google Workspace tools (`auth/google_auth.py`), idempotency keys on `POST /approvals/{action_id}/approve`, and cross-store export/deletion (`GET /account/export`, `DELETE /account`).
  - Optional Cloudflare Turnstile CAPTCHA verification (`X-Turnstile-Token` on `POST /auth/demo`) and sliding-window rate limits + daily spend caps (`GET /usage/caps`).
- **Centralized Rule-0 Configuration (`core/config.py`):** Unified Pydantic Settings model with `_meta(...)` annotations, automated `scripts.generate_config_docs` sync (`docs/CONFIGURATION.md`), `scripts.check_hardcoding`, and startup `core.doctor` diagnostics.
- **Resilience & Observability (`core/resilience.py`, `core/observability.py`, `db/qdrant_client.py`):**
  - Closed / Open / Half-Open circuit breaker around Groq primary routing & generation with transparent Gemini fallback.
  - PII-redacted JSON logging with `X-Request-ID` correlation, Langfuse v4 spans + LangSmith tracing, Sentry PII scrubbing, and `/metrics/summary` telemetry API.
  - Payload indexes (`user_id`, `agent`, `session_id`) automatically provisioned in Qdrant `ensure_collection()`.
- **Phase 8 Evaluation & Portfolio Suite:**
  - Expanded `tests/evals_dataset.json` to 110 labeled queries (single-agent, multi-step collaboration, ambiguous, adversarial/injection, and 6 non-English languages).
  - Added configurable regression thresholds (`EVAL_*` settings) and deterministic tests for corpus coverage, Pydantic tool-argument validation, approval-gate safety, citation filtering, and injection blocking.
  - Added `scripts/compress_demo.py`, `docs/DEMO_SCRIPT.md`, `docs/ADR.md`, `SECURITY.md`, and `CONTRIBUTING.md`.
- **Cloud Deployment & CI/CD (`.github/workflows/ci.yml`, `.github/workflows/deploy.yml`, `render.yaml`, `frontend/vercel.json`):**
  - Deployed frontend to Vercel and backend Docker service to Render (Supabase PostgreSQL, Upstash Redis TLS, Qdrant Cloud Free).
  - Full CI matrix: Python Ruff + Rule-0 + Alembic + Pytest (>=80% coverage) + PostgreSQL/Redis/Qdrant integration tests, Next.js lint/typecheck/tests/build/secret-scan, `pip-audit`, `npm audit`, and Trivy filesystem & image scans.

### Fixed
- **CI Security & Rule-0 Failures:** Upgraded vulnerable Python dependencies (`anyio`, `cryptography`, `dnspython`, `httplib2`, `langgraph-sdk`, `oauthlib`, `pillow`, `pyasn1`, `streamlit`, `urllib3`) to clear Trivy `CRITICAL`/`HIGH` advisories; added dummy CI environment keys to the Rule-0 config docs sync check step and OS package upgrades in Dockerfiles.
- **Production Deployment Fixes:** Stripped trailing slashes in `CORS_ORIGINS` parsing (`core/config.py`) to prevent browser CORS preflight mismatches; created missing Qdrant keyword payload indexes at startup (`db/qdrant_client.py`); fixed Supabase password-reset redirect docs (`/auth/reset`).

---

## [2.0.0] - Pre-Production Refactor

### Added
- FastAPI REST/SSE backend (`api/main.py`) decoupled from legacy Streamlit UI (`app.py`), Alembic SQLite/PostgreSQL migrations (`alembic/`), Qdrant vector memory (`gemini-embedding-2` 768d), Redis hot sliding memory with bounded in-memory fallback, and initial 20-query eval harness.
