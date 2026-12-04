# Privacy Policy

> **Notice:** This document describes how the Multi-Agent Personal Assistant application handles data based on its actual data stores, retention workers, and third-party integrations. Operators deploying this software must verify contact details and effective dates for their deployment.

## 1. Data We Collect and Store

### 1.1 Account & Authentication Data
- **Authenticated Users (via Supabase Auth):** Your Supabase user UUID (`sub`), email address (managed by Supabase Auth), authentication method, and session token claims (`iss`, `aud`, `exp`). The FastAPI backend verifies JWTs and never stores your password.
- **Guest Demo Sessions:** A randomly generated ephemeral `demo_<id>` identifier stored in a scoped server session with a limited lifetime (`GUEST_DEMO_TTL_SECONDS`).

### 1.2 Persistent Database (`PostgreSQL` / local `SQLite`)
All persisted records are isolated by `user_id`:
- **Chat Messages & Sessions (`conversations`, `chat_sessions`):** Your prompts, assistant replies, agent routing metadata, latency metrics, token usage, session titles, and timestamps.
- **Pending Approvals (`pending_actions`):** Drafted actions (e.g., simulated or owner-authorized emails and calendar events), expiration timestamps, execution outcomes, `request_id`, and anonymized `client_ip` (when configured).
- **Audit & Error Logs (`action_logs`, `error_logs`):** Action audit trail (with `request_id` and anonymized `client_ip`) and provider fallback/error records. Email addresses, phone numbers, and similar PII are redacted from logs where applicable.
- **Idempotency Records (`idempotency_keys`):** Temporary `Idempotency-Key` hashes and cached JSON responses used to prevent duplicate execution on retries.

### 1.3 In-Memory Cache & Rate-Limit Store (`Redis`)
- Short-lived hot conversation caches (`REDIS_MEMORY_TTL_SECONDS`).
- Cached geocoding/place query responses (`MAPS_CACHE_TTL_SECONDS`).
- Sliding/windowed rate-limit counters, daily spending cap counters (`usage:*`), active SSE stream concurrency slots, and optional runtime feature overrides.

### 1.4 Vector Memory (`Qdrant`)
- Semantic memory embeddings derived from your conversation exchanges, stored under payloads tagged and filtered strictly by `user_id` and `session_id` so one user cannot query another user's vectors.

### 1.5 Network & IP Handling
- When `TRUST_PROXY_HEADERS=true`, client IPs are read from configured proxy headers; otherwise from the direct socket peer.
- Before persisting `client_ip` to audit tables (`action_logs`, `pending_actions`), `ANONYMIZE_CLIENT_IP=true` masks IPv4 addresses to `/24` (`x.y.z.0`) and IPv6 addresses to `/48`.

---

## 2. Third-Party Services (Sub-Processors)

Depending on the features you invoke and deployment configuration, requests may be transmitted to:

1. **Supabase Auth** — Account signup, email verification, password reset, optional Google login, and JWT verification (`JWKS` / JWT secret).
2. **Groq** — Primary LLM inference for routing and specialized agents (`Research`, `Communication`, `Calendar`, `Maps`).
3. **Google Gemini** — Fallback/secondary LLM inference and text embeddings for semantic memory.
4. **Tavily & DuckDuckGo** — Live web search queries executed by the Research agent when web lookup is required.
5. **OpenStreetMap (Nominatim & Overpass API)** — Geocoding and nearby-place lookups executed by the Maps agent.
6. **Google Gmail & Google Calendar APIs** — **Owner-only.** Public visitors and authenticated non-owner users never access live Gmail or Calendar accounts; their write actions execute only as simulated `[DEMO]` actions behind explicit approval gates.
7. **Cloudflare Turnstile** *(optional, when `CAPTCHA_ENABLED=true`)* — Bot and abuse verification on guest demo creation or CAPTCHA challenge endpoints.
8. **Langfuse / LangSmith** *(optional, when configured)* — LLM observability traces with email/phone/key PII redaction applied before emission.
9. **Infrastructure Providers** — Managed PostgreSQL, Redis, Qdrant, backend compute, and frontend hosting providers chosen by the operator.

---

## 3. Data Retention & Automated Cleanup

The built-in retention worker (`core/retention.py`) periodically deletes expired or stale records according to operator configuration:
- **Action & Error Logs:** Deleted after `RETENTION_DAYS_LOGS` (default `90` days).
- **Idempotency Keys:** Deleted after expiration (`RETENTION_DAYS_IDEMPOTENCY`, default `2` days).
- **Inactive Conversations & Sessions:** Deleted when a user has had no recent conversation activity for `RETENTION_DAYS_INACTIVE_SESSIONS` (default `180` days), along with corresponding Qdrant vectors for inactive users.
- **Guest Demo Sessions:** Expire automatically per `GUEST_DEMO_TTL_SECONDS`.
- Active users' data is preserved while within active retention windows.

---

## 4. Your Rights & Controls

- **Export Your Data (`GET /account/export`):** Download all of your persisted sessions, messages, pending actions, action logs, and error logs in JSON format.
- **Clear a Session (`DELETE /memory/{session_id}`):** Delete messages, session metadata, pending actions, Redis cache keys, and Qdrant vectors for a specific conversation thread.
- **Delete Your Account (`DELETE /account`):** Permanently removes your PostgreSQL records, Redis hot cache keys, Qdrant vector points, and (for Supabase accounts when server admin credentials are configured) your Supabase Auth user record. Any partial store failure is explicitly reported in the response.

---

## 5. Security Controls

- All traffic in production requires TLS (`HTTPS`, `rediss://`, PostgreSQL SSL, and Qdrant API keys).
- Row-level `user_id` scoping is enforced on every database query, Redis key, Qdrant filter, approval endpoint, and idempotency key.
- Daily per-user and global spending caps (`DAILY_CAP_*`) and concurrent SSE limits guard against runaway usage.
