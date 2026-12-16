# Production Deployment Guide (`DEPLOYMENT.md`)

> **Deploy Policy:** Staging/production deployments are gated behind manual approval (`.github/workflows/deploy.yml` `workflow_dispatch` + GitHub `production` Environment). Do **not** trigger production deployments or enable paid tiers until reviewed and approved.

---

## 1. Hosting Architecture & Verified Free-Tier Limits

| Layer | Recommended Option | Free Tier Limits (Verified from Official Docs) | Alternative Option & Limits |
| --- | --- | --- | --- |
| **Frontend (Next.js 16)** | **Vercel Hobby** | `$0/mo` (non-commercial): `100 GB` Fast Data Transfer, `10 GB` Fast Origin Transfer, `1M` CDN requests & serverless invocations, `4 CPU-hrs`, max `300s` function duration, `45m` build timeout, `1` concurrent build (`vercel.com/docs/limits`). Exceeding limits pauses resources until reset. | **Netlify Free**: `$0/mo`, `300 credits/mo` hard cap (`15` credits/prod deploy, `20` credits/GB bandwidth, `10` credits/GB-hr compute, `2` credits/10k reqs; pauses when exhausted). |
| **Backend API (FastAPI Docker)** | **Render Free Web Service** | `$0/mo`: `512 MB` RAM (<1 vCPU), `750` free instance hours/month across free services, `500` hobby build minutes/mo, ephemeral filesystem (no local SQLite!). **Spins down after 15 min idle** (`~1 min` cold start). Starter (`$7/mo`) stays always-on. | **Fly.io**: Free `$5/mo` usage allowance once card added (`$1` without card), max `3` Machines; `shared-cpu-1x` (`256 MB` RAM) is `~$2.19/30d`, extra RAM `$6/GB-mo`. |
| **PostgreSQL (+ Auth)** | **Supabase Free** | `$0/mo`: `500 MB` database size, `50,000` MAU, `5 GB` egress, `1 GB` file storage, up to `2` active projects; **auto-pauses after 7 days inactivity** (data preserved). Pro (`$25/mo`) removes pausing & adds `8 GB` disk + daily backups. | **Neon Free**: `$0/mo`, `1 GB` storage/project (`20 GB` account cap), `100 CU-hrs/mo`, `5 GB` egress, `10` branches; scales to zero after `5 min` idle. |
| **Redis (Cache, Quotas, Locks)** | **Upstash Redis Free** | `$0/mo`: `250 MB` storage, `500,000` commands/mo, `10 GB` bandwidth, TLS (`rediss://`) included, max `1` free DB. | **Redis Cloud Essentials Free**: `$0/mo`, `30 MB` memory, `30` concurrent connections, `100` ops/sec, `5 GB` bandwidth, single-zone best-effort. |
| **Vector DB (Qdrant)** | **Qdrant Cloud Free Forever** | `$0/mo`: `0.5 vCPU`, `1 GB` RAM, `4 GB` disk (`~1M` 768-dim vectors). **Suspends after 1 week inactivity**, deleted after **4 weeks** inactivity. | **Self-hosted Qdrant volume** (Fly.io / persistent disk VPS): avoids auto-deletion; billed per attached disk & RAM (`~$0.15/GB-mo` volume + compute). |

---

## 2. Click-by-Click Deployment Setup

### Step 1: Provision Supabase (PostgreSQL + Auth)
1. Follow [SETUP_SUPABASE.md](./SETUP_SUPABASE.md) to create your project, enable email confirmation, and configure custom SMTP (built-in sender is strictly rate-limited).
2. Copy from **Project Settings -> Database -> Connection string (URI)** and convert prefix to SQLAlchemy asyncpg:
   `postgresql+asyncpg://postgres.<ref>:<password>@<host>:5432/postgres` (keep `POSTGRES_SSL_MODE=require`).
3. Keep `SUPABASE_SERVICE_ROLE_KEY` and `SUPABASE_JWT_SECRET` strictly in backend secrets — **never** place them in Vercel/frontend env vars.

### Step 2: Provision Upstash Redis
1. Sign in at [console.upstash.com](https://console.upstash.com), click **Create Database**, choose your closest region to Render (e.g., `us-east-1` or `eu-west-1`).
2. Copy the **TLS Redis URL** (`rediss://default:<password>@<host>:<port>`) and set:
   - `REDIS_URL=rediss://default:<password>@<host>:<port>` (or separate `REDIS_PASSWORD` + `rediss://<host>:<port>`)
   - `REDIS_SSL_CERT_REQS=required`

### Step 3: Provision Qdrant Cloud
1. Sign in at [cloud.qdrant.io](https://cloud.qdrant.io), click **Create Free Cluster** (`1 GB RAM / 4 GB Disk`).
2. Generate a cluster API key and set:
   - `QDRANT_URL=https://<cluster-id>.<region>.cloud.qdrant.io:6333`
   - `QDRANT_API_KEY=<your-qdrant-api-key>`

### Step 4: Deploy FastAPI Backend on Render (`render.yaml`)
1. In Render Dashboard, click **New -> Blueprint** (or **New Web Service -> Docker**) pointing at your repository (`Dockerfile`).
2. `render.yaml` pre-configures `healthCheckPath: /health/ready` and runs `python -m scripts.start_server` (`alembic upgrade head` then `uvicorn` on `${PORT:-8000}`, compatible with Render’s Free plan).
3. Add all `sync: false` secrets in Render **Environment**:
   - `APP_SECRET_KEY` (generate 32+ hex bytes via `python -c "import secrets; print(secrets.token_hex(32))"`)
   - `GROQ_API_KEY`, `GEMINI_API_KEY`, `TAVILY_API_KEY`
   - `DATABASE_URL`, `POSTGRES_SSL_MODE=require`, `REDIS_URL`, `REDIS_SSL_CERT_REQS=required`, `QDRANT_URL`, `QDRANT_API_KEY`
   - `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `OWNER_USER_ID`
   - `DEMO_MODE=true` (recommended for public portfolio demos)
   - `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` (`https://cloud.langfuse.com` for EU or `https://us.cloud.langfuse.com` for US — optional server-side LLM tracing with `redact_pii`)
   - `SENTRY_DSN` *(optional — private data automatically scrubbed before send)*

### Step 5: Deploy Next.js Frontend on Vercel (`frontend/vercel.json`)
1. In Vercel Dashboard, click **Add New -> Project** -> import your repo.
2. Set **Root Directory** to `frontend` (Vercel reads [frontend/vercel.json](../frontend/vercel.json)).
3. Add **Environment Variables** (all public `NEXT_PUBLIC_*`, copy non-secret defaults from `frontend/.env.example`):
   - `NEXT_PUBLIC_API_URL=https://<your-render-api>.onrender.com`
   - `NEXT_PUBLIC_SUPABASE_URL=https://<your-ref>.supabase.co`
   - `NEXT_PUBLIC_SUPABASE_ANON_KEY=<your-supabase-anon-key>`
   - Plus `NEXT_PUBLIC_AUTH_STORAGE_KEY`, `NEXT_PUBLIC_AUTH_MODE_COOKIE`, `NEXT_PUBLIC_AUTH_CALLBACK_PATH`, `NEXT_PUBLIC_LOGIN_PATH`, `NEXT_PUBLIC_WORKSPACE_PATH`, `NEXT_PUBLIC_RESET_PATH`, `NEXT_PUBLIC_PRIVACY_PATH`, `NEXT_PUBLIC_TERMS_PATH`, `NEXT_PUBLIC_REQUEST_TIMEOUT_MS`, `NEXT_PUBLIC_STREAM_TIMEOUT_MS`, `NEXT_PUBLIC_META_REVALIDATE_SECONDS`, `NEXT_PUBLIC_METRICS_DEFAULT_WINDOW_DAYS`, `NEXT_PUBLIC_LOGS_POLL_LIMIT`, `NEXT_PUBLIC_DEMO_PROMPTS_JSON`.
4. Deploy and copy your live Vercel domain `https://<your-app>.vercel.app`.

### Step 6: Cross-Domain CORS, Cookies & HTTPS Configuration
Because frontend (`vercel.app`) and API (`onrender.com`) run on two separate HTTPS origins:
1. **Render (`CORS_ORIGINS`):** set `CORS_ORIGINS=https://<your-app>.vercel.app` (no trailing slash!).
2. **Render Trusted Proxies (`TRUSTED_PROXIES`):** configure proxy CIDRs if needed for anonymized `client_ip` attribution, or leave default.
3. **Supabase Auth URLs:**
   - **Site URL:** `https://<your-app>.vercel.app`
   - **Additional Redirect URLs:** `https://<your-app>.vercel.app/auth/callback` and `https://<your-app>.vercel.app/auth/reset`
4. **Bearer Auth + Same-Origin SSR Cookies:** Browser requests send `Authorization: Bearer <jwt>` directly to `NEXT_PUBLIC_API_URL`, avoiding cross-site cookie rejections across `vercel.app` and `onrender.com`, while `@supabase/ssr` cookies stay first-party on the Vercel domain with `Strict-Transport-Security` and `Content-Security-Policy` headers active in [next.config.ts](../frontend/next.config.ts) & [proxy.ts](../frontend/src/proxy.ts).

---

## 3. GitHub Actions CI/CD Deploy Workflow (`.github/workflows/deploy.yml`)

1. In GitHub **Settings -> Environments**, create **`production`** and enable **Required reviewers** (yourself).
2. Add GitHub **Environment Secrets**:
   - `APP_SECRET_KEY`, `DATABASE_URL`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `TAVILY_API_KEY`
   - `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `RENDER_DEPLOY_HOOK_URL`, `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID`
3. Add GitHub **Environment Variables**: `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_URL`, `FRONTEND_URL`.
4. Trigger manually via **Actions -> Production Deploy -> Run workflow** (`workflow_dispatch`). It runs Ruff, hardcoding checks, config doc sync, backend pytest (>=80% cov), frontend lint/typecheck/tests/bundle-secret-check, Alembic migrations (`upgrade head` + `alembic check`), Render + Vercel deploys, and `scripts.e2e_fullstack_smoke`.

---

## 4. Monitoring, Error Tracking, Backup/Restore & Rollback

### Uptime Checks
- Point a free uptime monitor (Better Stack / UptimeRobot / Cron-job) at:
  - `https://<your-api>.onrender.com/health/live` (every 5 minutes — lightweight liveness)
  - `https://<your-api>.onrender.com/health/ready?strict=true` (checks Postgres, Redis, and Qdrant)
  - `https://<your-app>.vercel.app/`

### Optional LLM Tracing (Langfuse Cloud)
- Set `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, and `LANGFUSE_HOST` (`https://cloud.langfuse.com` EU or `https://us.cloud.langfuse.com` US) on Render only — never expose them in Vercel `NEXT_PUBLIC_*` variables.
- Leave `LANGSMITH_API_KEY` unset on Render unless intentionally enabled; [core/observability.py](../core/observability.py) runs `redact_pii()` on inputs/outputs/errors, propagates `environment`, `user_id`, `session_id`, and `request_id`, and flushes buffered spans on graceful shutdown.

### Optional Error Tracking (Sentry)
- Set `SENTRY_DSN=<your-dsn>` and keep `SENTRY_SEND_DEFAULT_PII=false`.
- `scrub_sentry_event()` in [core/observability.py](../core/observability.py) strips `authorization`, `cookie`, `set-cookie`, `x-api-key`, passwords/tokens, raw emails/IPs, and applies `redact_pii()` before events leave FastAPI. *(If enabling Sentry in production, add `sentry-sdk[fastapi]` to your deployment image/dependencies.)*

### Backup & Restore (PostgreSQL & Qdrant)
Use the portable backup utility [scripts/backup_restore.py](../scripts/backup_restore.py) (tested locally in `tests/test_deploy_ops.py`) or native tools:
```bash
# Portable JSON archive of all ORM tables + Qdrant vector collection:
uv run python -m scripts.backup_restore backup --dir ./backups/2026-12-04
uv run python -m scripts.backup_restore restore --dir ./backups/2026-12-04

# Native Postgres logical dump (when postgresql-client is available):
pg_dump "$DATABASE_URL_PG" --format=custom --no-owner -f backups/pg_backup.dump
pg_restore --dbname="$DATABASE_URL_PG" --clean --if-exists backups/pg_backup.dump
```

### Rollback Procedure
1. **Frontend (Vercel):** Open **Deployments**, click `...` on the previous healthy deployment -> **Instant Rollback**.
2. **Backend (Render):** Open **Events / Deploys** -> click **Rollback** on the last good deploy (Free plan retains the 2 most recent deploys; Starter retains full history).
3. **Database Migration Rollback (only if schema breaks compatibility):** Run `uv run alembic downgrade -1` against `DATABASE_URL` before rolling back code, or restore from the latest backup archive.
