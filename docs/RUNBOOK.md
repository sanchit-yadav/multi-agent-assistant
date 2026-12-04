# Operations Runbook (`RUNBOOK.md`)

On-call incident response procedures for production and public demo deployments.

---

## 1. Model Quota Exhaustion or Spending Caps (`HTTP 429`)

**Symptoms:**
- Users receive `429 Too Many Requests` with `"Daily ... cap reached"` or Groq `429 RateLimitError`.
- `GET /usage/caps` shows `user_used >= user_limit` or `app_capped: true`.
- `GET /metrics/summary` shows elevated `fallback_rate` and `ErrorLog` rows from `groq`.

**Mitigation & Recovery:**
1. Verify `/health/live` remains `200 OK` (quotas isolate impact without taking health checks down).
2. Confirm Groq-to-Gemini circuit breaker (`GROQ_CIRCUIT_FAILURE_THRESHOLD`, `GROQ_CIRCUIT_COOLDOWN_SECONDS`) is routing healthy traffic to `GEMINI_MODEL`.
3. Inspect Redis daily counters (`rl:cap:app:*:<YYYY-MM-DD>`) or adjust quotas in host env vars (`DAILY_APP_LLM_CALLS_LIMIT`, `DAILY_APP_TOKENS_LIMIT`, `DAILY_USER_LLM_CALLS_LIMIT`).
4. If external abuse is draining shared quotas, immediately set Redis runtime kill switch `flag:allow_public_demo = false` (or env `ALLOW_PUBLIC_DEMO=false`) and `flag:live_tools_enabled = false`.

---

## 2. Retired or Deprecated LLM / Embedding Model

**Symptoms:**
- `404` / `"model_decommissioned"` errors in `GET /logs/errors` or `core.doctor --check-models`.

**Mitigation & Recovery:**
1. Check current supported model IDs on Groq / Google AI Studio official docs.
2. Update environment variables on the API host (**zero code edits needed**):
   - Chat models: `GROQ_MODEL`, `GEMINI_MODEL`
   - Pricing rates: `MODEL_PRICING_JSON` (matches new model IDs)
3. Verify immediately after restart:
   ```bash
   uv run python -m core.doctor --check-models
   ```
4. **If `GEMINI_EMBEDDING_MODEL` or `QDRANT_VECTOR_SIZE` changed:** create a new collection name in `QDRANT_COLLECTION` (or recreate + re-index vectors from PostgreSQL `ConversationHistory`), because cosine similarity across mismatched vector spaces will corrupt recall.

---

## 3. Redis Outage or Connection Failure

**Symptoms:**
- In `APP_ENV=production`, startup fails fast (`require_shared_redis_in_production`) rather than splitting rate limits per worker.
- At runtime, `/health/ready` reports `status: "degraded"` (`redis: error: ...`) and logs show `"Redis unavailable; using in-memory fallback"`.

**Mitigation & Recovery:**
1. Check Upstash Redis console (database status, 500K/mo command cap, `250 MB` storage limit).
2. Verify `REDIS_URL` uses `rediss://` when TLS is required and `REDIS_PASSWORD` + `REDIS_SSL_CERT_REQS=required` match provider credentials.
3. While Redis is degraded across multiple API workers, temporarily flip `ALLOW_PUBLIC_DEMO=false` to prevent multi-worker rate-limit bypass until shared Redis recovers.

---

## 4. Qdrant Outage or Free Cluster Auto-Suspension

**Symptoms:**
- `/health/ready` reports `status: "degraded"` (`qdrant: error: ...`).
- Chat requests continue working (PostgreSQL + Redis caches stay active), but `search_memory` returns `[]` cleanly.

**Mitigation & Recovery:**
1. Check Qdrant Cloud dashboard — **Free clusters suspend after 7 days of inactivity and are deleted after 4 weeks**. Wake the cluster if suspended.
2. Verify `QDRANT_URL` (port `6333`) and `QDRANT_API_KEY`.
3. If a free cluster expired or was wiped, provision a new cluster, update `QDRANT_URL`/`QDRANT_API_KEY`, and run:
   ```bash
   uv run python -m scripts.backup_restore restore --dir ./backups/latest
   ```

---

## 5. Public Demo Abuse / Bot Flooding

**Symptoms:**
- Spikes in `guest_create_ip:*` counters, concurrent SSE rejections (`MAX_CONCURRENT_STREAMS_PER_USER`), or high `ErrorLog` / daily token spend.

**Immediate Containment (No Redeploy via Redis Override, or Env Toggle):**
1. Disable new guest demos instantly in Redis (`SET flag:allow_public_demo false`) or env (`ALLOW_PUBLIC_DEMO=false`).
2. If under active write flooding, activate read-only maintenance mode (`SET flag:maintenance_read_only true` or `MAINTENANCE_READ_ONLY=true`) — mutating endpoints cleanly return `503` while reads and health checks stay up.
3. Keep `DEMO_MODE=true` and `LIVE_TOOLS_ENABLED=false` unless owner live actions are explicitly required.
4. Tighten `RATE_LIMIT_MAX_PER_HOUR`, `GUEST_DEMO_MAX_PER_HOUR`, `DAILY_USER_LLM_CALLS_LIMIT`, or enable Cloudflare Turnstile (`CAPTCHA_ENABLED=true`).

---

## 6. Leaked Secret Incident Response

**Symptoms:**
- `trivy` / GitHub secret scanning / `npm run check:secrets` alert, accidental commit, or suspicious traffic in `GET /logs/actions`.

**Incident Steps (Execute in Order):**
1. **Contain:** Activate `MAINTENANCE_READ_ONLY=true` and `ALLOW_PUBLIC_DEMO=false` on the API service.
2. **Revoke & Rotate Every Potentially Exposed Credential:**
   - Rotate `APP_SECRET_KEY` (invalidates all existing guest demo tokens immediately).
   - Rotate `GROQ_API_KEY`, `GEMINI_API_KEY`, `TAVILY_API_KEY`.
   - Rotate `SUPABASE_SERVICE_ROLE_KEY` (and `SUPABASE_JWT_SECRET` if HS256 shared secret was ever used), `REDIS_PASSWORD`, `QDRANT_API_KEY`, `POSTGRES_PASSWORD`.
   - Update secrets on Render, Vercel, and GitHub Actions (`production` environment).
3. **Audit Impact:** Query `action_logs` (`request_id`, anonymized `client_ip`) and provider usage dashboards for unauthorized activity during the exposure window.
4. **Verify Clean Repository & Bundles:**
   ```bash
   uv run python -m scripts.check_hardcoding
   cd frontend && npm run build && npm run check:secrets
   ```
5. Restore normal service (`MAINTENANCE_READ_ONLY=false`) only after all rotated secrets are verified with `uv run python -m core.doctor`.
