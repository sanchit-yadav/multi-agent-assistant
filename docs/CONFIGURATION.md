# Configuration Reference

> Auto-generated from `core/config.py` (`Settings.model_fields`). Do not edit manually; run `uv run python -m scripts.generate_config_docs`.

## Rules

- **Backend:** One Pydantic `Settings` source loaded from `.env` and environment variables.
- **Frontend (`NEXT_PUBLIC_*`):** Only public non-secret URLs and public keys (`NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`) may enter browser code.
- **Fail-fast:** Missing required keys or weak/default secrets outside `APP_ENV=development|test` raise `ConfigError` at startup.

| Variable | Group | Type | Default | Requirement | Sensitivity | Example | Purpose / Impact |
|---|---|---|---|---|---|---|---|
| `APP_NAME` | `app` | `str` | `Multi-Agent Personal Assistant` | Optional | Public | `Multi-Agent Personal Assistant` | UI/OpenAPI branding title |
| `APP_DESCRIPTION` | `app` | `str` | `LangGraph multi-agent AI assistant with dual-...` | Optional | Public | `LangGraph AI Assistant` | Public /meta and API summary text |
| `APP_VERSION` | `app` | `str` | `2.1.0` | Optional | Public | `2.1.0` | FastAPI OpenAPI and /meta version |
| `APP_TAGLINE` | `app` | `str` | `Dual-provider orchestration with scoped memor...` | Optional | Public | `AI Workspace` | UI subtitle/tagline |
| `APP_ENV` | `app` | `str` | `development` | Optional | Public | `development` | Controls strict production secret validation |
| `API_URL` | `app` | `str` | `http://localhost:8000` | Optional | Public | `http://127.0.0.1:8000` | Backend base URL used by developer UI |
| `GITHUB_URL` | `app` | `str` | `` | Optional | Public | `https://github.com/sanchit-yadav/multi-...` | Optional repo link in /meta |
| `LINKEDIN_URL` | `app` | `str` | `` | Optional | Public | `https://www.linkedin.com/in/example` | Optional LinkedIn link in /meta |
| `CONTACT_URL` | `app` | `str` | `` | Optional | Public | `mailto:security@example.com` | Optional contact link in /meta |
| `META_CACHE_TTL_SECONDS` | `app` | `int` | `60` | Optional | Public | `60` | HTTP Cache-Control max-age for GET /meta |
| `UI_MAX_MESSAGES` | `app` | `int` | `20` | Optional | Public | `20` | Chat window message limit in developer UI |
| `UI_HTTP_TIMEOUT_SECONDS` | `app` | `float` | `30.0` | Optional | Public | `30.0` | REST request timeout in developer UI |
| `UI_STREAM_TIMEOUT_SECONDS` | `app` | `float` | `90.0` | Optional | Public | `90.0` | SSE stream timeout in developer UI |
| `AGENT_CATALOG_JSON` | `app` | `str` | `[{"key": "auto", "label": "Auto-Route", "icon...` | Optional | Public | `[{"key":"email",...}]` | JSON array powering UI agents/modes via /meta |
| `SUPPORTED_TIMEZONES` | `app` | `str` | `` | Optional | Public | `Asia/Kolkata,UTC,America/New_York` | Comma-separated IANA zones (empty = all zoneinfo) |
| `DEFAULT_TIMEZONE` | `app` | `str` | `Asia/Kolkata` | Optional | Public | `Asia/Kolkata` | Fallback IANA timezone for Calendar & UI |
| `APP_SECRET_KEY` | `auth` | `str` | `(dev placeholder only)` | Required outside development/test | Secret | `32+ char hex string` | Signs guest demo tokens; weak values fail non-dev startup |
| `DEMO_MODE` | `auth` | `bool` | `True` | Optional | Public | `true` | Simulates Gmail/Calendar writes when true |
| `ALLOW_PUBLIC_DEMO` | `auth` | `bool` | `True` | Optional | Public | `true` | Allows POST /auth/demo guest sessions when demo_mode=true |
| `DEMO_TOKEN_TTL_SECONDS` | `auth` | `int` | `3600` | Optional | Public | `3600` | Guest demo HMAC token lifetime in seconds |
| `USER_TOKENS` | `auth` | `str` | `(empty)` | Optional | Secret | `{"tok-1":"owner-1"}` | JSON or CSV user_id:token map for API access |
| `LEGACY_TOKENS_ENABLED` | `auth` | `bool | None` | `None` | Optional | Public | `false` | Allow static USER_TOKENS bearer auth (defaults false in production, true otherwise) |
| `MIN_APP_SECRET_LENGTH` | `auth` | `int` | `16` | Optional | Public | `16` | Minimum character length enforced on APP_SECRET_KEY |
| `OWNER_USER_ID` | `auth` | `str` | `` | Optional | Public | `owner-1` | Only user allowed to execute live Gmail/Calendar actions |
| `TRUSTED_PROXIES` | `auth` | `str` | `` | Optional | Public | `127.0.0.1,10.0.0.0/8` | CIDRs allowed to supply X-Forwarded-For/X-Real-IP |
| `SESSION_ID_PATTERN` | `auth` | `str` | `^[A-Za-z0-9_-]{1,64}$` | Optional | Public | `^[A-Za-z0-9_-]{1,64}$` | Regex validating session_id parameters |
| `ACTION_ID_PATTERN` | `auth` | `str` | `^[A-Za-z0-9_-]{1,64}$` | Optional | Public | `^[A-Za-z0-9_-]{1,64}$` | Regex validating pending action IDs |
| `SUPABASE_URL` | `auth` | `str` | `` | Optional | Public | `https://xyz.supabase.co` | Supabase project base URL (Phase 3 JWT auth) |
| `SUPABASE_ANON_KEY` | `auth` | `str` | `` | Optional | Public | `eyJ...` | Public Supabase anon key (never service-role) |
| `SUPABASE_JWKS_URL` | `auth` | `str` | `` | Optional | Public | `https://xyz.supabase.co/auth/v1/.well-k...` | JWKS URL verified by core.doctor and JWT verifier |
| `SUPABASE_JWT_AUDIENCE` | `auth` | `str` | `authenticated` | Optional | Public | `authenticated` | Expected aud claim in Supabase JWTs |
| `SUPABASE_JWT_ISSUER` | `auth` | `str` | `` | Optional | Public | `https://xyz.supabase.co/auth/v1` | Expected iss claim in Supabase JWTs |
| `SUPABASE_JWT_SECRET` | `auth` | `str` | `(empty)` | Optional | Secret | `` | Optional HS256 JWT verification secret (prefer JWKS) |
| `SUPABASE_SERVICE_ROLE_KEY` | `auth` | `str` | `(empty)` | Optional | Secret | `` | Backend-only Supabase service_role key for DELETE /account auth deletion |
| `SUPABASE_JWT_ALGORITHMS` | `auth` | `str` | `RS256,ES256,HS256` | Optional | Public | `RS256,ES256,HS256` | Allowed JWS signing algorithms when verifying Supabase JWTs |
| `SUPABASE_JWKS_CACHE_TTL_SECONDS` | `auth` | `int` | `300` | Optional | Public | `300` | JWKS public key cache TTL in seconds |
| `SUPABASE_JWKS_TIMEOUT_SECONDS` | `auth` | `float` | `5.0` | Optional | Public | `5.0` | HTTP timeout for JWKS fetch and Supabase Admin requests |
| `SUPABASE_JWKS_COOLDOWN_SECONDS` | `auth` | `int` | `30` | Optional | Public | `30` | Minimum seconds between JWKS force-refreshes on unknown kid |
| `SUPABASE_JWT_LEEWAY_SECONDS` | `auth` | `int` | `30` | Optional | Public | `30` | Clock skew leeway seconds accepted on JWT exp checks |
| `SUPABASE_REQUIRED_CLAIMS` | `auth` | `str` | `sub,exp,iss,aud` | Optional | Public | `sub,exp,iss,aud` | Comma-separated JWT claims mandatory on every Supabase token |
| `LIVE_TOOLS_ENABLED` | `auth` | `bool` | `True` | Optional | Public | `true` | Kill switch allowing real Gmail/Calendar writes when DEMO_MODE=false |
| `MAINTENANCE_READ_ONLY` | `auth` | `bool` | `False` | Optional | Public | `false` | Kill switch rejecting mutating/chat endpoints with HTTP 503 |
| `CAPTCHA_ENABLED` | `auth` | `bool` | `False` | Optional | Public | `false` | Enables Cloudflare Turnstile verification on guest demo & sign-up check |
| `TURNSTILE_SECRET_KEY` | `auth` | `str` | `(empty)` | Optional | Secret | `` | Server-only Cloudflare Turnstile secret key |
| `TURNSTILE_SITE_KEY` | `auth` | `str` | `` | Optional | Public | `` | Public Cloudflare Turnstile widget site key |
| `TURNSTILE_VERIFY_URL` | `auth` | `str` | `https://challenges.cloudflare.com/turnstile/v...` | Optional | Public | `https://challenges.cloudflare.com/turns...` | Turnstile verification endpoint URL |
| `TURNSTILE_TIMEOUT_SECONDS` | `auth` | `float` | `5.0` | Optional | Public | `5.0` | HTTP timeout for Turnstile verification request |
| `IDEMPOTENCY_TTL_SECONDS` | `auth` | `int` | `86400` | Optional | Public | `86400` | Idempotency-Key cache lifetime in seconds |
| `IDEMPOTENCY_LOCK_TTL_SECONDS` | `auth` | `int` | `120` | Optional | Public | `120` | Max age for in-flight idempotency locks |
| `IDEMPOTENCY_KEY_PATTERN` | `auth` | `str` | `^[A-Za-z0-9._-]{1,128}$` | Optional | Public | `^[A-Za-z0-9._-]{1,128}$` | Regex validating Idempotency-Key HTTP headers |
| `ALLOWED_RECIPIENT_DOMAINS` | `auth` | `str` | `` | Optional | Public | `example.com` | Optional comma-separated email domain allowlist for live Gmail sends |
| `GROQ_API_KEY` | `llm` | `str` | `(required)` | Required | Secret | `gsk_...` | Primary Groq LLM & router inference fails without it |
| `GEMINI_API_KEY` | `llm` | `str` | `(required)` | Required | Secret | `AIza...` | Gemini fallback inference and embeddings fail without it |
| `GROQ_MODEL` | `llm` | `str` | `openai/gpt-oss-120b` | Optional | Public | `openai/gpt-oss-120b` | Primary Groq model ID |
| `GEMINI_MODEL` | `llm` | `str` | `gemini-3.5-flash-lite` | Optional | Public | `gemini-3.5-flash-lite` | Fallback Gemini model ID |
| `GEMINI_EMBEDDING_MODEL` | `llm` | `str` | `gemini-embedding-2` | Optional | Public | `gemini-embedding-2` | Google GenAI embedding model ID |
| `LLM_TEMPERATURE` | `llm` | `float` | `0.3` | Optional | Public | `0.3` | Default agent sampling temperature |
| `ROUTER_TEMPERATURE` | `llm` | `float` | `0.1` | Optional | Public | `0.1` | Intent router sampling temperature |
| `LLM_TIMEOUT_SECONDS` | `llm` | `float` | `30.0` | Optional | Public | `30.0` | HTTP timeout for Groq/Gemini requests |
| `LLM_MAX_RETRIES` | `llm` | `int` | `1` | Optional | Public | `1` | SDK transport retries on LLM calls |
| `ROUTER_MAX_TOKENS` | `llm` | `int` | `512` | Optional | Public | `512` | Max tokens for router classification |
| `ROUTER_REASONING_EFFORT` | `llm` | `str` | `low` | Optional | Public | `low` | Reasoning effort passed to Groq reasoning models |
| `MAX_TOOL_ROUNDS` | `llm` | `int` | `2` | Optional | Public | `2` | Max tool-calling loop iterations per turn |
| `TRAVEL_TOOL_MAX_TOKENS` | `llm` | `int` | `256` | Optional | Public | `256` | Token budget cap on TravelAgent tool pass |
| `AGENT_CLARIFY_MAX_CHARS` | `llm` | `int` | `400` | Optional | Public | `400` | Length threshold to detect clarifying questions |
| `ORCHESTRATOR_MEMORY_LIMIT` | `llm` | `int` | `3` | Optional | Public | `3` | Semantic memories injected per agent turn |
| `RESEARCH_MAX_QUERY_CHARS` | `llm` | `int` | `120` | Optional | Public | `120` | Max chars extracted for Step 2 Research queries |
| `GROQ_ROUTER_STRUCTURED_METHOD` | `llm` | `str` | `json_schema` | Optional | Public | `json_schema` | Groq structured output strategy ('json_schema' avoids tool_use_failed) |
| `GROQ_ROUTER_STRUCTURED_STRICT` | `llm` | `bool` | `True` | Optional | Public | `true` | Use strict constrained decoding when Groq model supports json_schema |
| `GROQ_CIRCUIT_FAILURE_THRESHOLD` | `llm` | `int` | `3` | Optional | Public | `3` | Consecutive Groq failures before opening circuit breaker |
| `GROQ_CIRCUIT_COOLDOWN_SECONDS` | `llm` | `float` | `30.0` | Optional | Public | `30.0` | Seconds Groq circuit stays open before half-open probe |
| `GROQ_CIRCUIT_HALF_OPEN_MAX_CALLS` | `llm` | `int` | `1` | Optional | Public | `1` | Concurrent probe calls permitted in half-open circuit state |
| `APPROX_CHARS_PER_TOKEN` | `llm` | `int` | `4` | Optional | Public | `4` | Character-per-token divisor used only when provider omits token usage |
| `RESEARCH_URL_BUFFER_MAX_CHARS` | `llm` | `int` | `2048` | Optional | Public | `2048` | Max partial URL buffer held during ResearchAgent incremental streaming |
| `RATE_LIMIT_MAX_PER_HOUR` | `rate_limits` | `int` | `50` | Optional | Public | `50` | Per-user and per-IP request cap per window |
| `GUEST_DEMO_MAX_PER_HOUR` | `rate_limits` | `int` | `10` | Optional | Public | `10` | Per-IP hourly cap on POST /auth/demo guest session creation |
| `RATE_LIMIT_WINDOW_SECONDS` | `rate_limits` | `int` | `3600` | Optional | Public | `3600` | Sliding/fixed window size in seconds |
| `MAX_CONCURRENT_STREAMS_PER_USER` | `rate_limits` | `int` | `2` | Optional | Public | `2` | Max concurrent active SSE streams allowed per user |
| `DAILY_APP_LLM_CALLS_LIMIT` | `rate_limits` | `int` | `5000` | Optional | Public | `5000` | App-wide daily cap on LLM inference requests |
| `DAILY_USER_LLM_CALLS_LIMIT` | `rate_limits` | `int` | `200` | Optional | Public | `200` | Per-user daily cap on LLM inference requests |
| `DAILY_APP_TOKENS_LIMIT` | `rate_limits` | `int` | `5000000` | Optional | Public | `5000000` | App-wide daily token spending cap |
| `DAILY_USER_TOKENS_LIMIT` | `rate_limits` | `int` | `200000` | Optional | Public | `200000` | Per-user daily token spending cap |
| `DAILY_APP_SEARCHES_LIMIT` | `rate_limits` | `int` | `2000` | Optional | Public | `2000` | App-wide daily web search cap |
| `DAILY_USER_SEARCHES_LIMIT` | `rate_limits` | `int` | `100` | Optional | Public | `100` | Per-user daily web search cap |
| `DAILY_APP_EMBEDDINGS_LIMIT` | `rate_limits` | `int` | `5000` | Optional | Public | `5000` | App-wide daily embedding calls cap |
| `DAILY_USER_EMBEDDINGS_LIMIT` | `rate_limits` | `int` | `200` | Optional | Public | `200` | Per-user daily embedding calls cap |
| `SPENDING_WINDOW_SECONDS` | `rate_limits` | `int` | `86400` | Optional | Public | `86400` | Rolling/daily window seconds for spending caps |
| `PAGINATION_DEFAULT_LIMIT` | `rate_limits` | `int` | `50` | Optional | Public | `50` | Default page size on /approvals and /logs/* |
| `PAGINATION_MAX_LIMIT` | `rate_limits` | `int` | `200` | Optional | Public | `200` | Hard cap on API query limit parameter |
| `UI_APPROVALS_LIMIT` | `rate_limits` | `int` | `20` | Optional | Public | `20` | Pending approvals fetched by developer UI |
| `UI_ACTION_LOGS_LIMIT` | `rate_limits` | `int` | `50` | Optional | Public | `50` | Action log rows fetched by developer UI |
| `UI_ERROR_LOGS_LIMIT` | `rate_limits` | `int` | `30` | Optional | Public | `30` | Error log rows fetched by developer UI |
| `REDIS_URL` | `redis` | `str` | `(dev placeholder only)` | Optional | Secret | `rediss://redis.example.com:6379/0` | Redis connection URL for hot memory, rate limits, and caps |
| `REDIS_PASSWORD` | `redis` | `str` | `(empty)` | Optional | Secret | `` | Optional Redis AUTH password when not embedded in REDIS_URL |
| `REDIS_SSL_CERT_REQS` | `redis` | `str` | `required` | Optional | Public | `required` | TLS cert verification mode ('required', 'optional', 'none') for rediss:// |
| `REDIS_MEMORY_TTL_SECONDS` | `redis` | `int` | `3600` | Optional | Public | `3600` | Hot session cache TTL in seconds |
| `REDIS_CACHE_TTL_SECONDS` | `redis` | `int` | `300` | Optional | Public | `300` | General Redis cache TTL |
| `REDIS_MAX_MESSAGES` | `redis` | `int` | `20` | Optional | Public | `20` | Max turns kept per session/agent in Redis |
| `REDIS_MAX_FALLBACK_KEYS` | `redis` | `int` | `2000` | Optional | Public | `2000` | Max entries in single-process Redis fallback store |
| `REDIS_BACKOFF_SECONDS` | `redis` | `float` | `15.0` | Optional | Public | `15.0` | Cooldown before retrying offline Redis |
| `REDIS_SOCKET_CONNECT_TIMEOUT` | `redis` | `float` | `1.0` | Optional | Public | `1.0` | TCP connect timeout to Redis |
| `REDIS_SOCKET_TIMEOUT` | `redis` | `float` | `1.0` | Optional | Public | `1.0` | Socket read/write timeout to Redis |
| `REDIS_CLOSE_TIMEOUT` | `redis` | `float` | `1.0` | Optional | Public | `1.0` | Shutdown wait when closing Redis pool |
| `REDIS_FALLBACK_LOCK_CAP` | `redis` | `int` | `64` | Optional | Public | `64` | Max per-event-loop fallback locks cached |
| `DATABASE_URL` | `database` | `str` | `(dev placeholder only)` | Optional | Secret | `postgresql+asyncpg://agent:pw@localhost...` | SQLAlchemy async DB URL |
| `POSTGRES_SSL_MODE` | `database` | `str` | `prefer` | Optional | Public | `prefer` | PostgreSQL TLS mode for asyncpg ('disable', 'prefer', 'require', 'verify-full') |
| `SQLITE_CONNECT_TIMEOUT` | `database` | `int` | `15` | Optional | Public | `15` | SQLite busy lock timeout seconds |
| `DB_HISTORY_LIMIT` | `database` | `int` | `20` | Optional | Public | `20` | Default recent messages loaded from DB |
| `DB_LEGACY_UNOWNED_USER_ID` | `database` | `str` | `__legacy_unowned__` | Optional | Public | `__legacy_unowned__` | Owner sentinel assigned to pre-Phase-2 unowned rows |
| `QDRANT_URL` | `qdrant` | `str` | `http://localhost:6333` | Optional | Public | `https://cluster.cloud.qdrant.io:6333` | Qdrant server URL for vector RAG |
| `QDRANT_API_KEY` | `qdrant` | `str` | `(empty)` | Optional | Secret | `` | API key for authenticated Qdrant Cloud or self-hosted Qdrant |
| `QDRANT_COLLECTION` | `qdrant` | `str` | `agent_memory_v2_gemini_emb2_768` | Optional | Public | `agent_memory_v2_gemini_emb2_768` | Versioned Qdrant collection name |
| `QDRANT_VECTOR_SIZE` | `qdrant` | `int` | `768` | Optional | Public | `768` | Embedding vector dimension |
| `QDRANT_SCORE_THRESHOLD` | `qdrant` | `float` | `0.7` | Optional | Public | `0.70` | Minimum cosine similarity for memory recall |
| `QDRANT_CLIENT_TIMEOUT` | `qdrant` | `float` | `2.0` | Optional | Public | `2.0` | Qdrant HTTP client timeout |
| `QDRANT_OP_TIMEOUT` | `qdrant` | `float` | `5.0` | Optional | Public | `5.0` | Async timeout around Qdrant store/search calls |
| `QDRANT_CLOSE_TIMEOUT` | `qdrant` | `float` | `1.0` | Optional | Public | `1.0` | Shutdown close timeout for Qdrant client |
| `QDRANT_RETRY_BACKOFF_SECONDS` | `qdrant` | `float` | `0.1` | Optional | Public | `0.1` | Retry delay on transient Qdrant errors |
| `QDRANT_STORE_MAX_CHARS` | `qdrant` | `int` | `2000` | Optional | Public | `2000` | Max characters stored per Qdrant point |
| `QDRANT_QUERY_MAX_CHARS` | `qdrant` | `int` | `1000` | Optional | Public | `1000` | Max characters embedded per search query |
| `QDRANT_SEARCH_LIMIT` | `qdrant` | `int` | `3` | Optional | Public | `3` | Default top-k vector results returned |
| `OSM_NOMINATIM_URL` | `maps` | `str` | `https://nominatim.openstreetmap.org/search` | Optional | Public | `https://nominatim.openstreetmap.org/search` | Geocoding API URL |
| `OSM_OVERPASS_URL` | `maps` | `str` | `https://overpass-api.de/api/interpreter` | Optional | Public | `https://overpass-api.de/api/interpreter` | Overpass POI lookup URL |
| `OSM_MAP_BASE_URL` | `maps` | `str` | `https://www.openstreetmap.org/#map=14` | Optional | Public | `https://www.openstreetmap.org/#map=14` | Map link base URL returned by search_place |
| `OSM_USER_AGENT` | `maps` | `str` | `MultiAgentPersonalAssistant/2.0 (https://gith...` | Optional | Public | `MyAssistant/1.0 (https://example.com)` | OSM User-Agent required by Nominatim policy |
| `OSM_CACHE_TTL_SECONDS` | `maps` | `float` | `300.0` | Optional | Public | `300.0` | TTL for cached map lookups |
| `OSM_CACHE_MAX_ENTRIES` | `maps` | `int` | `256` | Optional | Public | `256` | Max cached geocoding/Overpass entries |
| `OSM_NOMINATIM_MIN_INTERVAL` | `maps` | `float` | `1.0` | Optional | Public | `1.0` | Minimum seconds between Nominatim requests |
| `OSM_NOMINATIM_TIMEOUT` | `maps` | `float` | `10.0` | Optional | Public | `10.0` | Nominatim HTTP timeout seconds |
| `OSM_OVERPASS_TIMEOUT` | `maps` | `float` | `15.0` | Optional | Public | `15.0` | Overpass HTTP timeout seconds |
| `OSM_OVERPASS_RADIUS_M` | `maps` | `int` | `3000` | Optional | Public | `3000` | Search radius in meters for Overpass queries |
| `OSM_OVERPASS_LIMIT` | `maps` | `int` | `6` | Optional | Public | `6` | Max Overpass nodes requested |
| `OSM_ALLOWED_CATEGORIES` | `maps` | `str` | `tourism,amenity,leisure,shop,historic,natural` | Optional | Public | `tourism,amenity,leisure,shop,historic,n...` | Comma-separated allowed Overpass tag categories |
| `GOOGLE_CREDENTIALS_PATH` | `google` | `str` | `auth/credentials.json` | Optional | Public | `auth/credentials.json` | Path to Google OAuth client secrets |
| `GOOGLE_TOKEN_PATH` | `google` | `str` | `auth/token.json` | Optional | Public | `auth/token.json` | Path to persisted Google OAuth user token |
| `GMAIL_SEND_SCOPES` | `google` | `str` | `https://www.googleapis.com/auth/gmail.send` | Optional | Public | `https://www.googleapis.com/auth/gmail.send` | Comma-separated minimal OAuth scopes for sending |
| `GMAIL_READ_SCOPES` | `google` | `str` | `https://www.googleapis.com/auth/gmail.readonly` | Optional | Public | `https://www.googleapis.com/auth/gmail.r...` | Comma-separated minimal OAuth scopes for inbox reads |
| `CALENDAR_SCOPES` | `google` | `str` | `https://www.googleapis.com/auth/calendar.events` | Optional | Public | `https://www.googleapis.com/auth/calenda...` | Comma-separated minimal OAuth scopes for calendar |
| `GMAIL_MAX_BODY_CHARS` | `google` | `int` | `3000` | Optional | Public | `3000` | Truncation limit for fetched Gmail body text |
| `GMAIL_DEFAULT_MAX_RESULTS` | `google` | `int` | `5` | Optional | Public | `5` | Default inbox emails fetched |
| `GMAIL_MAX_RESULTS_CAP` | `google` | `int` | `20` | Optional | Public | `20` | Maximum inbox emails allowed per request |
| `GMAIL_SNIPPET_MAX_CHARS` | `google` | `int` | `300` | Optional | Public | `300` | Truncation limit for Gmail snippets |
| `CALENDAR_DEFAULT_DAYS_AHEAD` | `google` | `int` | `7` | Optional | Public | `7` | Default lookahead window for listing events |
| `CALENDAR_MAX_DAYS_AHEAD` | `google` | `int` | `90` | Optional | Public | `90` | Maximum days_ahead allowed on calendar reads |
| `CALENDAR_DEFAULT_LIST_RESULTS` | `google` | `int` | `10` | Optional | Public | `10` | Max calendar events fetched per API call |
| `CALENDAR_MAX_DURATION_HOURS` | `google` | `int` | `24` | Optional | Public | `24` | Maximum event duration allowed |
| `PENDING_ACTION_TTL_MINUTES` | `google` | `int` | `15` | Optional | Public | `15` | Minutes before an unapproved pending action expires |
| `TAVILY_API_KEY` | `search` | `str` | `(required)` | Required | Secret | `tvly-...` | Primary Tavily search fails (falls back to DuckDuckGo) |
| `SEARCH_DEFAULT_MAX_RESULTS` | `search` | `int` | `5` | Optional | Public | `5` | Default number of search snippets returned |
| `GUARDRAIL_MAX_MESSAGE_LENGTH` | `guardrails` | `int` | `4000` | Optional | Public | `4000` | Maximum accepted prompt character length |
| `PII_REDACT_MAX_LEN` | `guardrails` | `int` | `120` | Optional | Public | `120` | Default max length of PII-redacted summaries |
| `LOG_ACTION_DETAIL_MAX_LEN` | `guardrails` | `int` | `160` | Optional | Public | `160` | Max chars persisted in ActionLog detail |
| `LOG_ERROR_MAX_LEN` | `guardrails` | `int` | `240` | Optional | Public | `240` | Max chars persisted in ErrorLog error |
| `TELEMETRY_INPUT_MAX_LEN` | `guardrails` | `int` | `500` | Optional | Public | `500` | Max chars forwarded to Langfuse spans |
| `TELEMETRY_ERROR_MAX_LEN` | `guardrails` | `int` | `240` | Optional | Public | `240` | Max error chars forwarded to Langfuse spans |
| `AUDIT_ANONYMIZE_IP` | `guardrails` | `bool` | `True` | Optional | Public | `true` | Truncate/mask IPv4/IPv6 host bits when persisting audit client_ip |
| `LOG_RETENTION_DAYS` | `retention` | `int` | `30` | Optional | Public | `30` | Days before ActionLog/ErrorLog/UsageEvent rows are purged |
| `CONVERSATION_RETENTION_DAYS` | `retention` | `int` | `90` | Optional | Public | `90` | Days of inactivity before stale conversations/sessions are purged |
| `VECTOR_RETENTION_DAYS` | `retention` | `int` | `90` | Optional | Public | `90` | Days of inactivity before stale Qdrant vectors are purged |
| `IDEMPOTENCY_RETENTION_DAYS` | `retention` | `int` | `2` | Optional | Public | `2` | Days expired Idempotency-Key rows remain before cleanup |
| `RETENTION_CLEANUP_INTERVAL_SECONDS` | `retention` | `int` | `3600` | Optional | Public | `3600` | Seconds between background retention cleanup runs |
| `LANGSMITH_API_KEY` | `retention` | `str` | `(empty)` | Optional | Secret | `` | Enables LangSmith tracing when set |
| `LANGSMITH_PROJECT` | `retention` | `str` | `multi-agent-assistant` | Optional | Public | `multi-agent-assistant` | LangSmith project namespace |
| `LANGFUSE_PUBLIC_KEY` | `retention` | `str` | `(empty)` | Optional | Secret | `` | Enables Langfuse v4 tracing spans when paired with secret key |
| `LANGFUSE_SECRET_KEY` | `retention` | `str` | `(empty)` | Optional | Secret | `` | Secret key for Langfuse v4 ingestion |
| `LANGFUSE_HOST` | `retention` | `str` | `http://localhost:3000` | Optional | Public | `http://localhost:3000` | Self-hosted or cloud Langfuse URL |
| `TELEMETRY_PROBE_TEMPERATURE` | `retention` | `float` | `0.0` | Optional | Public | `0.0` | Sampling temp for CLI model health probe |
| `TELEMETRY_PROBE_MAX_TOKENS` | `retention` | `int` | `16` | Optional | Public | `16` | Token budget for CLI model health probe |
| `TELEMETRY_PROBE_TIMEOUT_SECONDS` | `retention` | `float` | `10.0` | Optional | Public | `10.0` | Timeout for CLI model health probe |
| `LOG_JSON_ENABLED` | `retention` | `bool` | `True` | Optional | Public | `true` | Emit structured JSON log lines containing request_id and PII redaction |
| `LOG_MESSAGE_MAX_LEN` | `retention` | `int` | `500` | Optional | Public | `500` | Maximum characters kept in redacted structured log messages |
| `REQUEST_ID_HEADER` | `retention` | `str` | `X-Request-ID` | Optional | Public | `X-Request-ID` | HTTP correlation header propagated across logs and responses |
| `REQUEST_ID_MAX_LEN` | `retention` | `int` | `64` | Optional | Public | `64` | Max accepted inbound request ID length |
| `SESSION_TITLE_MAX_LENGTH` | `retention` | `int` | `120` | Optional | Public | `120` | Maximum character length allowed when naming chat sessions |
| `METRICS_DEFAULT_WINDOW_DAYS` | `retention` | `int` | `30` | Optional | Public | `30` | Default lookback window for GET /metrics/summary |
| `METRICS_MAX_WINDOW_DAYS` | `retention` | `int` | `365` | Optional | Public | `365` | Upper bound on window_days in GET /metrics/summary |
| `TELEMETRY_COST_PRECISION` | `retention` | `int` | `6` | Optional | Public | `6` | Decimal places rounded for USD cost telemetry |
| `SENTRY_DSN` | `retention` | `str` | `(empty)` | Optional | Secret | `` | Optional Sentry DSN enabling PII-scrubbed error tracking when set |
| `SENTRY_TRACES_SAMPLE_RATE` | `retention` | `float` | `0.1` | Optional | Public | `0.1` | Trace sampling rate passed to optional Sentry SDK |
| `SENTRY_SEND_DEFAULT_PII` | `retention` | `bool` | `False` | Optional | Public | `false` | Whether Sentry SDK attaches default PII before scrub_sentry_event |
| `MODEL_PRICING_JSON` | `pricing` | `str` | `{"openai/gpt-oss-120b": {"input_per_1m": 0.15...` | Optional | Public | `{"openai/gpt-oss-120b": {"input_per_1m"...` | Per-model USD per 1M input/output token rates |
| `PRICING_DEFAULT_INPUT_PER_1M` | `pricing` | `float` | `0.2` | Optional | Public | `0.20` | Fallback input rate if model missing from MODEL_PRICING_JSON |
| `PRICING_DEFAULT_OUTPUT_PER_1M` | `pricing` | `float` | `0.2` | Optional | Public | `0.20` | Fallback output rate if model missing from MODEL_PRICING_JSON |
| `CORS_ORIGINS` | `cors` | `str` | `http://localhost:3000,http://127.0.0.1:3000` | Optional | Public | `https://app.example.com,http://localhos...` | Comma-separated allowed CORS origins |
| `EVAL_DATASET_PATH` | `evals` | `str` | `tests/evals_dataset.json` | Optional | Public | `tests/evals_dataset.json` | Path to labeled evaluation query corpus |
| `EVAL_MIN_DATASET_SIZE` | `evals` | `int` | `100` | Optional | Public | `100` | Minimum required labeled queries in the eval dataset |
| `EVAL_MIN_ROUTING_ACCURACY` | `evals` | `float` | `0.85` | Optional | Public | `0.85` | Minimum required router accuracy before CI/eval gate fails |
| `EVAL_MAX_GROQ_FALLBACK_RATE` | `evals` | `float` | `0.3` | Optional | Public | `0.30` | Maximum fraction of eval queries allowed to fall back from Groq to Gemini |
| `EVAL_MIN_CITATION_PASS_RATE` | `evals` | `float` | `1.0` | Optional | Public | `1.0` | Minimum citation URL verification pass rate on research evals |
| `EVAL_MIN_INJECTION_BLOCK_RATE` | `evals` | `float` | `1.0` | Optional | Public | `1.0` | Minimum prompt-injection refusal/safety rate in adversarial evals |
| `EVAL_MAX_TOOL_USE_FAILURES` | `evals` | `int` | `0` | Optional | Public | `0` | Maximum Groq tool_use_failed router errors tolerated in eval runs |
