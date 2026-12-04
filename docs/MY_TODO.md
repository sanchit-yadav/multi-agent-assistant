# Manual Steps Checklist (`MY_TODO.md`)

Tasks you must complete directly because they require your accounts, secrets, payments, or manual recordings. Work through these in order as phases unlock.

---

## Phase 1 (Now)
- [ ] Verify your local `.env` includes strong non-default `APP_SECRET_KEY` (generate via `python -c "import secrets; print(secrets.token_hex(32))"`) alongside real `GROQ_API_KEY`, `GEMINI_API_KEY`, and `TAVILY_API_KEY`.
- [ ] Run `uv run python -m core.doctor` locally and confirm all configured checks pass.

## Phase 2 (Approval Gate Before Live Routing Evals)
- [ ] Approve spending minimal API tokens when ready to run the before/after live Groq routing benchmark.

## Phase 3 (Supabase Project Setup — Guide in `docs/SETUP_SUPABASE.md`)
- [ ] Create a Supabase project (free tier) and copy `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and JWKS URL.
- [ ] Enable Email/Password auth + Email Confirmation and add local (`http://localhost:3000/auth/callback`) & production redirect URLs.
- [ ] Configure custom SMTP before production launch (built-in Supabase email sender is strictly rate-limited).
- [ ] Optionally enable Google sign-in provider in Supabase (for app login only; live Gmail/Calendar stays owner-only via `OWNER_USER_ID`).
- [ ] Store Supabase Service-Role key **only** on backend secrets (for `DELETE /account` user removal) — never expose in `frontend/.env*`.

## Phase 4 (Optional CAPTCHA)
- [ ] If enabling CAPTCHA for guest demo & sign-up, create a free Cloudflare Turnstile widget and add `TURNSTILE_SECRET_KEY` (backend) and `NEXT_PUBLIC_TURNSTILE_SITE_KEY` (frontend).

## Phase 6 (Local Docker Verification)
- [ ] Start Docker Desktop locally (`npipe:////./pipe/dockerDesktopLinuxEngine` was unavailable during agent verification).
- [ ] Ensure `.env` has `APP_SECRET_KEY`, `POSTGRES_PASSWORD`, `GROQ_API_KEY`, `GEMINI_API_KEY`, and `TAVILY_API_KEY` set (zero weak defaults are baked into Compose).
- [ ] Run full-stack build and startup:
  ```bash
  docker compose up --build -d postgres redis qdrant api web
  docker compose ps
  ```
- [ ] Confirm every service (`agent_api`, `agent_web`, `agent_postgres`, `agent_redis`, `agent_qdrant`) reports `(healthy)`, then run the automated E2E smoke test:
  ```bash
  uv run python -m scripts.e2e_fullstack_smoke --api-url http://127.0.0.1:8000 --web-url http://127.0.0.1:3000
  ```
- [ ] Tear down containers cleanly when finished testing: `docker compose down -v` (or keep running without `-v`).

## Phase 7 (Hosting & Deployment — Approval Gate)
- [ ] Review [DEPLOYMENT.md](./DEPLOYMENT.md) and [RUNBOOK.md](./RUNBOOK.md).
- [ ] Create free-tier accounts on **Supabase** (DB + Auth), **Upstash** (Redis TLS), **Qdrant Cloud** (Free cluster), **Render** (FastAPI Docker), and **Vercel** (Next.js `frontend/`).
- [ ] Populate Render Environment secrets (`APP_SECRET_KEY`, `DATABASE_URL`, `POSTGRES_SSL_MODE=require`, `REDIS_URL`, `REDIS_SSL_CERT_REQS=required`, `QDRANT_URL`, `QDRANT_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `TAVILY_API_KEY`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `OWNER_USER_ID`, `CORS_ORIGINS`, optional `SENTRY_DSN`).
- [ ] Populate Vercel Environment variables (`NEXT_PUBLIC_*` ONLY — never service-role or API secrets).
- [ ] Add GitHub `production` Environment Protection + Secrets (`RENDER_DEPLOY_HOOK_URL`, `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID`, `DATABASE_URL`, etc.) per [DEPLOYMENT.md](./DEPLOYMENT.md).
- [ ] Explicitly approve and trigger **Actions -> Production Deploy (`workflow_dispatch`)** when ready to go live; verify end-to-end links afterward.

## Phase 8 (Final Media & Cleanup)
- [ ] Approve running the expanded 100+ query live eval benchmark with your API keys.
- [ ] Record fresh compressed `< 2–3 MB` demo clips following the shot list and remove the legacy 56 MiB GIFs.
- [ ] Rotate any old secret that ever existed in prior terminal logs or old Docker builds.
- [ ] Approve deleting merged historical branches locally and on GitHub.
