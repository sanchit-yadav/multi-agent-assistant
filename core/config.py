import json
from functools import lru_cache
from zoneinfo import available_timezones

from pydantic import BaseModel, Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

_FIELD_HELP: dict[str, tuple[str, str]] = {
    "groq_api_key": (
        "Required for primary Groq LLM routing and agent inference.",
        "https://console.groq.com/keys",
    ),
    "gemini_api_key": (
        "Required for Gemini fallback inference and embeddings (gemini-embedding-2).",
        "https://aistudio.google.com/apikey",
    ),
    "tavily_api_key": (
        "Required for primary live web search in ResearchAgent.",
        "https://app.tavily.com/home",
    ),
    "app_secret_key": (
        "Required to sign HMAC guest demo tokens securely outside local development.",
        "Generate >=32 random hex chars via `python -c \"import secrets; print(secrets.token_hex(32))\"`",
    ),
}

_DEFAULT_AGENTS_JSON = json.dumps([
    {
        "key": "auto",
        "label": "Auto-Route",
        "icon": "✨",
        "description": "LangGraph classifies intent and routes to the best agent automatically.",
        "enabled": True,
    },
    {
        "key": "collaborate",
        "label": "Collaborate",
        "icon": "🤝",
        "description": "Two-step handoff where one agent gathers data and a second acts.",
        "enabled": True,
    },
    {
        "key": "email",
        "label": "Email",
        "icon": "📧",
        "description": "Inbox search, sanitized body reading, and approval-gated email drafts.",
        "enabled": True,
    },
    {
        "key": "research",
        "label": "Research",
        "icon": "🔍",
        "description": "Web search (Tavily -> DuckDuckGo) with strict source URL verification.",
        "enabled": True,
    },
    {
        "key": "calendar",
        "label": "Calendar",
        "icon": "📅",
        "description": "Timezone-aware schedule checks and approval-gated event scheduling.",
        "enabled": True,
    },
    {
        "key": "travel",
        "label": "Travel",
        "icon": "✈️",
        "description": "OpenStreetMap place lookup, nearby discovery, and itinerary planning.",
        "enabled": True,
    },
])

_DEFAULT_PRICING_JSON = json.dumps({
    "openai/gpt-oss-120b": {"input_per_1m": 0.15, "output_per_1m": 0.75},
    "gemini-3.5-flash-lite": {"input_per_1m": 0.075, "output_per_1m": 0.30},
    "gemini-embedding-2": {"input_per_1m": 0.02, "output_per_1m": 0.0},
})

_INSECURE_SECRET_VALUES = {
    "",
    "change-me",
    "replace-with-long-random-secret",
    "dev-secret",
    "dev-local-only-secret-change-me",
}


class ConfigError(RuntimeError):
    """Raised when required configuration is missing or violates security/validation rules."""


def _meta(
    group: str,
    *,
    secret: bool = False,
    required_hint: str = "Optional",
    example: str = "",
    impact: str = "",
) -> dict:
    return {
        "group": group,
        "secret": secret,
        "required_hint": required_hint,
        "example": example,
        "impact": impact,
    }


class AppSettings(BaseModel):
    name: str
    description: str
    version: str
    tagline: str
    env: str
    api_url: str
    github_url: str
    linkedin_url: str
    contact_url: str
    meta_cache_ttl_seconds: int
    ui_max_messages: int
    ui_http_timeout_seconds: float
    ui_stream_timeout_seconds: float
    agents: list[dict]
    timezones: list[str]
    default_timezone: str


class AuthSettings(BaseModel):
    app_secret_key: str
    demo_mode: bool
    allow_public_demo: bool
    demo_token_ttl_seconds: int
    legacy_tokens_enabled: bool
    min_app_secret_length: int
    user_tokens: str
    owner_user_id: str
    trusted_proxies: str
    session_id_pattern: str
    action_id_pattern: str
    supabase_url: str
    supabase_anon_key: str
    supabase_service_role_key: str
    supabase_jwks_url: str
    supabase_jwt_audience: str
    supabase_jwt_issuer: str
    supabase_jwt_secret: str
    supabase_jwt_algorithms: list[str]
    supabase_jwks_cache_ttl_seconds: int
    supabase_jwks_timeout_seconds: float
    supabase_jwks_cooldown_seconds: int
    supabase_jwt_leeway_seconds: int
    supabase_required_claims: list[str]
    live_tools_enabled: bool
    maintenance_read_only: bool
    captcha_enabled: bool
    turnstile_secret_key: str
    turnstile_site_key: str
    turnstile_verify_url: str
    turnstile_timeout_seconds: float
    idempotency_ttl_seconds: int
    idempotency_lock_ttl_seconds: int
    idempotency_key_pattern: str
    allowed_recipient_domains: list[str]

    @property
    def resolved_supabase_jwks_url(self) -> str:
        if self.supabase_jwks_url.strip():
            return self.supabase_jwks_url.strip()
        if self.supabase_url.strip():
            return f"{self.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
        return ""

    @property
    def resolved_supabase_jwt_issuer(self) -> str:
        if self.supabase_jwt_issuer.strip():
            return self.supabase_jwt_issuer.strip()
        if self.supabase_url.strip():
            return f"{self.supabase_url.rstrip('/')}/auth/v1"
        return ""


class LLMSettings(BaseModel):
    groq_api_key: str
    gemini_api_key: str
    groq_model: str
    gemini_model: str
    gemini_embedding_model: str
    temperature: float
    router_temperature: float
    timeout_seconds: float
    max_retries: int
    router_max_tokens: int
    router_reasoning_effort: str
    groq_router_structured_method: str
    groq_router_structured_strict: bool
    groq_circuit_failure_threshold: int
    groq_circuit_cooldown_seconds: float
    groq_circuit_half_open_max_calls: int
    approx_chars_per_token: int
    max_tool_rounds: int
    travel_tool_max_tokens: int
    clarify_max_chars: int
    orchestrator_memory_limit: int
    research_max_query_chars: int
    research_url_buffer_max_chars: int


class RateLimitSettings(BaseModel):
    max_requests_per_hour: int
    guest_demo_max_per_hour: int
    window_seconds: int
    max_concurrent_streams_per_user: int
    daily_app_llm_calls_limit: int
    daily_user_llm_calls_limit: int
    daily_app_tokens_limit: int
    daily_user_tokens_limit: int
    daily_app_searches_limit: int
    daily_user_searches_limit: int
    daily_app_embeddings_limit: int
    daily_user_embeddings_limit: int
    spending_window_seconds: int
    pagination_default_limit: int
    pagination_max_limit: int
    ui_approvals_limit: int
    ui_action_logs_limit: int
    ui_error_logs_limit: int


class RedisSettings(BaseModel):
    url: str
    password: str
    ssl_cert_reqs: str
    memory_ttl_seconds: int
    cache_ttl_seconds: int
    max_messages: int
    max_fallback_keys: int
    backoff_seconds: float
    socket_connect_timeout: float
    socket_timeout: float
    close_timeout: float
    fallback_lock_cap: int


class PostgresSettings(BaseModel):
    database_url: str
    ssl_mode: str
    sqlite_connect_timeout: int
    history_limit: int
    legacy_unowned_user_id: str


class QdrantSettings(BaseModel):
    url: str
    api_key: str
    collection: str
    vector_size: int
    score_threshold: float
    client_timeout: float
    op_timeout: float
    close_timeout: float
    retry_backoff_seconds: float
    store_max_chars: int
    query_max_chars: int
    search_limit: int


class MapsSettings(BaseModel):
    nominatim_url: str
    overpass_url: str
    map_base_url: str
    user_agent: str
    cache_ttl_seconds: float
    cache_max_entries: int
    nominatim_min_interval: float
    nominatim_timeout: float
    overpass_timeout: float
    overpass_radius_m: int
    overpass_limit: int
    allowed_categories: tuple[str, ...]


class GoogleSettings(BaseModel):
    credentials_path: str
    token_path: str
    gmail_send_scopes: list[str]
    gmail_read_scopes: list[str]
    calendar_scopes: list[str]
    gmail_max_body_chars: int
    gmail_default_max_results: int
    gmail_max_results_cap: int
    gmail_snippet_max_chars: int
    calendar_default_days_ahead: int
    calendar_max_days_ahead: int
    calendar_default_list_results: int
    calendar_max_duration_hours: int
    pending_action_ttl_minutes: int


class SearchSettings(BaseModel):
    tavily_api_key: str
    default_max_results: int


class GuardrailSettings(BaseModel):
    max_message_length: int
    pii_redact_max_len: int
    action_detail_max_len: int
    error_log_max_len: int
    telemetry_input_max_len: int
    telemetry_error_max_len: int
    audit_anonymize_ip: bool


class RetentionSettings(BaseModel):
    log_retention_days: int
    conversation_retention_days: int
    vector_retention_days: int
    idempotency_retention_days: int
    retention_cleanup_interval_seconds: int
    langsmith_api_key: str
    langsmith_project: str
    langfuse_public_key: str
    langfuse_secret_key: str
    langfuse_host: str
    probe_temperature: float
    probe_max_tokens: int
    probe_timeout_seconds: float


class PricingSettings(BaseModel):
    models: dict[str, dict[str, float]]
    default_input_per_1m: float
    default_output_per_1m: float

    def estimate_cost_usd(self, model: str, input_tokens: int, output_tokens: int) -> float:
        rates = self.models.get(model)
        if not rates:
            in_rate = self.default_input_per_1m
            out_rate = self.default_output_per_1m
        else:
            in_rate = float(rates.get("input_per_1m", self.default_input_per_1m))
            out_rate = float(rates.get("output_per_1m", self.default_output_per_1m))
        return ((max(0, input_tokens) * in_rate) + (max(0, output_tokens) * out_rate)) / 1_000_000.0


class CorsSettings(BaseModel):
    origins: list[str]


class ObservabilitySettings(BaseModel):
    log_json_enabled: bool
    log_message_max_len: int
    request_id_header: str
    request_id_max_len: int
    session_title_max_length: int
    metrics_default_window_days: int
    metrics_max_window_days: int
    telemetry_cost_precision: int
    sentry_dsn: str
    sentry_traces_sample_rate: float
    sentry_send_default_pii: bool


class EvalSettings(BaseModel):
    dataset_path: str
    min_dataset_size: int
    min_routing_accuracy: float
    max_groq_fallback_rate: float
    min_citation_pass_rate: float
    min_injection_block_rate: float
    max_tool_use_failures: int


def get_field_fix_url(field_name: str) -> str:
    return _FIELD_HELP.get(field_name, ("", ""))[1]


def _format_validation_error(err: ValidationError) -> str:
    lines: list[str] = ["Invalid or missing application configuration:"]
    for item in err.errors():
        loc = ".".join(str(x) for x in item.get("loc", [])) or "config"
        env_name = loc.upper()
        reason, hint = _FIELD_HELP.get(
            loc,
            (item.get("msg", "Invalid value."), f"Set {env_name} in .env or environment variables."),
        )
        lines.append(f"- {env_name}: {reason} Fix: {hint} (detail: {item.get('msg')})")
    return "\n".join(lines)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    # ── App & UI Branding ─────────────────────────────────────────────────────
    app_name: str = Field(
        default="Multi-Agent Personal Assistant",
        json_schema_extra=_meta("app", example="Multi-Agent Personal Assistant", impact="UI/OpenAPI branding title"),
    )
    app_description: str = Field(
        default="LangGraph multi-agent AI assistant with dual-provider failover and human-in-the-loop approvals.",
        json_schema_extra=_meta("app", example="LangGraph AI Assistant", impact="Public /meta and API summary text"),
    )
    app_version: str = Field(
        default="2.1.0",
        json_schema_extra=_meta("app", example="2.1.0", impact="FastAPI OpenAPI and /meta version"),
    )
    app_tagline: str = Field(
        default="Dual-provider orchestration with scoped memory and approval gates",
        json_schema_extra=_meta("app", example="AI Workspace", impact="UI subtitle/tagline"),
    )
    app_env: str = Field(
        default="development",
        json_schema_extra=_meta("app", example="development", impact="Controls strict production secret validation"),
    )
    api_url: str = Field(
        default="http://localhost:8000",
        json_schema_extra=_meta("app", example="http://127.0.0.1:8000", impact="Backend base URL used by developer UI"),
    )
    github_url: str = Field(
        default="",
        json_schema_extra=_meta("app", example="https://github.com/sanchit-yadav/multi-agent-assistant", impact="Optional repo link in /meta"),
    )
    linkedin_url: str = Field(
        default="",
        json_schema_extra=_meta("app", example="https://www.linkedin.com/in/example", impact="Optional LinkedIn link in /meta"),
    )
    contact_url: str = Field(
        default="",
        json_schema_extra=_meta("app", example="mailto:security@example.com", impact="Optional contact link in /meta"),
    )
    meta_cache_ttl_seconds: int = Field(
        default=60,
        ge=0,
        json_schema_extra=_meta("app", example="60", impact="HTTP Cache-Control max-age for GET /meta"),
    )
    ui_max_messages: int = Field(
        default=20,
        ge=1,
        le=200,
        json_schema_extra=_meta("app", example="20", impact="Chat window message limit in developer UI"),
    )
    ui_http_timeout_seconds: float = Field(
        default=30.0,
        gt=0,
        json_schema_extra=_meta("app", example="30.0", impact="REST request timeout in developer UI"),
    )
    ui_stream_timeout_seconds: float = Field(
        default=90.0,
        gt=0,
        json_schema_extra=_meta("app", example="90.0", impact="SSE stream timeout in developer UI"),
    )
    agent_catalog_json: str = Field(
        default=_DEFAULT_AGENTS_JSON,
        json_schema_extra=_meta("app", example='[{"key":"email",...}]', impact="JSON array powering UI agents/modes via /meta"),
    )
    supported_timezones: str = Field(
        default="",
        json_schema_extra=_meta("app", example="Asia/Kolkata,UTC,America/New_York", impact="Comma-separated IANA zones (empty = all zoneinfo)"),
    )
    default_timezone: str = Field(
        default="Asia/Kolkata",
        json_schema_extra=_meta("app", example="Asia/Kolkata", impact="Fallback IANA timezone for Calendar & UI"),
    )

    # ── Auth & Security ───────────────────────────────────────────────────────
    app_secret_key: str = Field(
        default="dev-local-only-secret-change-me",
        json_schema_extra=_meta("auth", secret=True, required_hint="Required outside development/test", example="32+ char hex string", impact="Signs guest demo tokens; weak values fail non-dev startup"),
    )
    demo_mode: bool = Field(
        default=True,
        json_schema_extra=_meta("auth", example="true", impact="Simulates Gmail/Calendar writes when true"),
    )
    allow_public_demo: bool = Field(
        default=True,
        json_schema_extra=_meta("auth", example="true", impact="Allows POST /auth/demo guest sessions when demo_mode=true"),
    )
    demo_token_ttl_seconds: int = Field(
        default=3600,
        ge=60,
        le=86400,
        json_schema_extra=_meta("auth", example="3600", impact="Guest demo HMAC token lifetime in seconds"),
    )
    user_tokens: str = Field(
        default="",
        json_schema_extra=_meta("auth", secret=True, example='{"tok-1":"owner-1"}', impact="JSON or CSV user_id:token map for API access"),
    )
    legacy_tokens_enabled: bool | None = Field(
        default=None,
        json_schema_extra=_meta("auth", example="false", impact="Allow static USER_TOKENS bearer auth (defaults false in production, true otherwise)"),
    )
    min_app_secret_length: int = Field(
        default=16,
        ge=8,
        le=128,
        json_schema_extra=_meta("auth", example="16", impact="Minimum character length enforced on APP_SECRET_KEY"),
    )
    owner_user_id: str = Field(
        default="",
        json_schema_extra=_meta("auth", example="owner-1", impact="Only user allowed to execute live Gmail/Calendar actions"),
    )
    trusted_proxies: str = Field(
        default="",
        json_schema_extra=_meta("auth", example="127.0.0.1,10.0.0.0/8", impact="CIDRs allowed to supply X-Forwarded-For/X-Real-IP"),
    )
    session_id_pattern: str = Field(
        default=r"^[A-Za-z0-9_-]{1,64}$",
        json_schema_extra=_meta("auth", example=r"^[A-Za-z0-9_-]{1,64}$", impact="Regex validating session_id parameters"),
    )
    action_id_pattern: str = Field(
        default=r"^[A-Za-z0-9_-]{1,64}$",
        json_schema_extra=_meta("auth", example=r"^[A-Za-z0-9_-]{1,64}$", impact="Regex validating pending action IDs"),
    )
    supabase_url: str = Field(
        default="",
        json_schema_extra=_meta("auth", example="https://xyz.supabase.co", impact="Supabase project base URL (Phase 3 JWT auth)"),
    )
    supabase_anon_key: str = Field(
        default="",
        json_schema_extra=_meta("auth", example="eyJ...", impact="Public Supabase anon key (never service-role)"),
    )
    supabase_jwks_url: str = Field(
        default="",
        json_schema_extra=_meta("auth", example="https://xyz.supabase.co/auth/v1/.well-known/jwks.json", impact="JWKS URL verified by core.doctor and JWT verifier"),
    )
    supabase_jwt_audience: str = Field(
        default="authenticated",
        json_schema_extra=_meta("auth", example="authenticated", impact="Expected aud claim in Supabase JWTs"),
    )
    supabase_jwt_issuer: str = Field(
        default="",
        json_schema_extra=_meta("auth", example="https://xyz.supabase.co/auth/v1", impact="Expected iss claim in Supabase JWTs"),
    )
    supabase_jwt_secret: str = Field(
        default="",
        json_schema_extra=_meta("auth", secret=True, example="", impact="Optional HS256 JWT verification secret (prefer JWKS)"),
    )
    supabase_service_role_key: str = Field(
        default="",
        json_schema_extra=_meta("auth", secret=True, example="", impact="Backend-only Supabase service_role key for DELETE /account auth deletion"),
    )
    supabase_jwt_algorithms: str = Field(
        default="RS256,ES256,HS256",
        json_schema_extra=_meta("auth", example="RS256,ES256,HS256", impact="Allowed JWS signing algorithms when verifying Supabase JWTs"),
    )
    supabase_jwks_cache_ttl_seconds: int = Field(
        default=300,
        ge=10,
        le=86400,
        json_schema_extra=_meta("auth", example="300", impact="JWKS public key cache TTL in seconds"),
    )
    supabase_jwks_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        le=30.0,
        json_schema_extra=_meta("auth", example="5.0", impact="HTTP timeout for JWKS fetch and Supabase Admin requests"),
    )
    supabase_jwks_cooldown_seconds: int = Field(
        default=30,
        ge=1,
        le=300,
        json_schema_extra=_meta("auth", example="30", impact="Minimum seconds between JWKS force-refreshes on unknown kid"),
    )
    supabase_jwt_leeway_seconds: int = Field(
        default=30,
        ge=0,
        le=300,
        json_schema_extra=_meta("auth", example="30", impact="Clock skew leeway seconds accepted on JWT exp checks"),
    )
    supabase_required_claims: str = Field(
        default="sub,exp,iss,aud",
        json_schema_extra=_meta("auth", example="sub,exp,iss,aud", impact="Comma-separated JWT claims mandatory on every Supabase token"),
    )
    live_tools_enabled: bool = Field(
        default=True,
        json_schema_extra=_meta("auth", example="true", impact="Kill switch allowing real Gmail/Calendar writes when DEMO_MODE=false"),
    )
    maintenance_read_only: bool = Field(
        default=False,
        json_schema_extra=_meta("auth", example="false", impact="Kill switch rejecting mutating/chat endpoints with HTTP 503"),
    )
    captcha_enabled: bool = Field(
        default=False,
        json_schema_extra=_meta("auth", example="false", impact="Enables Cloudflare Turnstile verification on guest demo & sign-up check"),
    )
    turnstile_secret_key: str = Field(
        default="",
        json_schema_extra=_meta("auth", secret=True, example="", impact="Server-only Cloudflare Turnstile secret key"),
    )
    turnstile_site_key: str = Field(
        default="",
        json_schema_extra=_meta("auth", example="", impact="Public Cloudflare Turnstile widget site key"),
    )
    turnstile_verify_url: str = Field(
        default="https://challenges.cloudflare.com/turnstile/v0/siteverify",
        json_schema_extra=_meta("auth", example="https://challenges.cloudflare.com/turnstile/v0/siteverify", impact="Turnstile verification endpoint URL"),
    )
    turnstile_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        le=30.0,
        json_schema_extra=_meta("auth", example="5.0", impact="HTTP timeout for Turnstile verification request"),
    )
    idempotency_ttl_seconds: int = Field(
        default=86400,
        ge=60,
        json_schema_extra=_meta("auth", example="86400", impact="Idempotency-Key cache lifetime in seconds"),
    )
    idempotency_lock_ttl_seconds: int = Field(
        default=120,
        ge=5,
        json_schema_extra=_meta("auth", example="120", impact="Max age for in-flight idempotency locks"),
    )
    idempotency_key_pattern: str = Field(
        default=r"^[A-Za-z0-9._-]{1,128}$",
        json_schema_extra=_meta("auth", example=r"^[A-Za-z0-9._-]{1,128}$", impact="Regex validating Idempotency-Key HTTP headers"),
    )
    allowed_recipient_domains: str = Field(
        default="",
        json_schema_extra=_meta("auth", example="example.com", impact="Optional comma-separated email domain allowlist for live Gmail sends"),
    )

    # ── LLM Providers & Agent Budgets ─────────────────────────────────────────
    groq_api_key: str = Field(
        ...,
        json_schema_extra=_meta("llm", secret=True, required_hint="Required", example="gsk_...", impact="Primary Groq LLM & router inference fails without it"),
    )
    gemini_api_key: str = Field(
        ...,
        json_schema_extra=_meta("llm", secret=True, required_hint="Required", example="AIza...", impact="Gemini fallback inference and embeddings fail without it"),
    )
    groq_model: str = Field(
        default="openai/gpt-oss-120b",
        json_schema_extra=_meta("llm", example="openai/gpt-oss-120b", impact="Primary Groq model ID"),
    )
    gemini_model: str = Field(
        default="gemini-3.5-flash-lite",
        json_schema_extra=_meta("llm", example="gemini-3.5-flash-lite", impact="Fallback Gemini model ID"),
    )
    gemini_embedding_model: str = Field(
        default="gemini-embedding-2",
        json_schema_extra=_meta("llm", example="gemini-embedding-2", impact="Google GenAI embedding model ID"),
    )
    llm_temperature: float = Field(
        default=0.3,
        ge=0.0,
        le=2.0,
        json_schema_extra=_meta("llm", example="0.3", impact="Default agent sampling temperature"),
    )
    router_temperature: float = Field(
        default=0.1,
        ge=0.0,
        le=2.0,
        json_schema_extra=_meta("llm", example="0.1", impact="Intent router sampling temperature"),
    )
    llm_timeout_seconds: float = Field(
        default=30.0,
        gt=0,
        json_schema_extra=_meta("llm", example="30.0", impact="HTTP timeout for Groq/Gemini requests"),
    )
    llm_max_retries: int = Field(
        default=1,
        ge=0,
        le=5,
        json_schema_extra=_meta("llm", example="1", impact="SDK transport retries on LLM calls"),
    )
    router_max_tokens: int = Field(
        default=512,
        ge=64,
        le=4096,
        json_schema_extra=_meta("llm", example="512", impact="Max tokens for router classification"),
    )
    router_reasoning_effort: str = Field(
        default="low",
        json_schema_extra=_meta("llm", example="low", impact="Reasoning effort passed to Groq reasoning models"),
    )
    max_tool_rounds: int = Field(
        default=2,
        ge=1,
        le=8,
        json_schema_extra=_meta("llm", example="2", impact="Max tool-calling loop iterations per turn"),
    )
    travel_tool_max_tokens: int = Field(
        default=256,
        ge=32,
        le=4096,
        json_schema_extra=_meta("llm", example="256", impact="Token budget cap on TravelAgent tool pass"),
    )
    agent_clarify_max_chars: int = Field(
        default=400,
        ge=50,
        json_schema_extra=_meta("llm", example="400", impact="Length threshold to detect clarifying questions"),
    )
    orchestrator_memory_limit: int = Field(
        default=3,
        ge=1,
        le=20,
        json_schema_extra=_meta("llm", example="3", impact="Semantic memories injected per agent turn"),
    )
    research_max_query_chars: int = Field(
        default=120,
        ge=32,
        le=500,
        json_schema_extra=_meta("llm", example="120", impact="Max chars extracted for Step 2 Research queries"),
    )
    groq_router_structured_method: str = Field(
        default="json_schema",
        json_schema_extra=_meta("llm", example="json_schema", impact="Groq structured output strategy ('json_schema' avoids tool_use_failed)"),
    )
    groq_router_structured_strict: bool = Field(
        default=True,
        json_schema_extra=_meta("llm", example="true", impact="Use strict constrained decoding when Groq model supports json_schema"),
    )
    groq_circuit_failure_threshold: int = Field(
        default=3,
        ge=1,
        le=50,
        json_schema_extra=_meta("llm", example="3", impact="Consecutive Groq failures before opening circuit breaker"),
    )
    groq_circuit_cooldown_seconds: float = Field(
        default=30.0,
        ge=1.0,
        le=600.0,
        json_schema_extra=_meta("llm", example="30.0", impact="Seconds Groq circuit stays open before half-open probe"),
    )
    groq_circuit_half_open_max_calls: int = Field(
        default=1,
        ge=1,
        le=10,
        json_schema_extra=_meta("llm", example="1", impact="Concurrent probe calls permitted in half-open circuit state"),
    )
    approx_chars_per_token: int = Field(
        default=4,
        ge=1,
        le=20,
        json_schema_extra=_meta("llm", example="4", impact="Character-per-token divisor used only when provider omits token usage"),
    )
    research_url_buffer_max_chars: int = Field(
        default=2048,
        ge=128,
        le=16384,
        json_schema_extra=_meta("llm", example="2048", impact="Max partial URL buffer held during ResearchAgent incremental streaming"),
    )

    # ── Rate Limits & Pagination ──────────────────────────────────────────────
    rate_limit_max_per_hour: int = Field(
        default=50,
        ge=1,
        json_schema_extra=_meta("rate_limits", example="50", impact="Per-user and per-IP request cap per window"),
    )
    guest_demo_max_per_hour: int = Field(
        default=10,
        ge=1,
        le=1000,
        json_schema_extra=_meta("rate_limits", example="10", impact="Per-IP hourly cap on POST /auth/demo guest session creation"),
    )
    rate_limit_window_seconds: int = Field(
        default=3600,
        ge=1,
        json_schema_extra=_meta("rate_limits", example="3600", impact="Sliding/fixed window size in seconds"),
    )
    max_concurrent_streams_per_user: int = Field(
        default=2,
        ge=1,
        le=20,
        json_schema_extra=_meta("rate_limits", example="2", impact="Max concurrent active SSE streams allowed per user"),
    )
    daily_app_llm_calls_limit: int = Field(
        default=5000,
        ge=1,
        json_schema_extra=_meta("rate_limits", example="5000", impact="App-wide daily cap on LLM inference requests"),
    )
    daily_user_llm_calls_limit: int = Field(
        default=200,
        ge=1,
        json_schema_extra=_meta("rate_limits", example="200", impact="Per-user daily cap on LLM inference requests"),
    )
    daily_app_tokens_limit: int = Field(
        default=5000000,
        ge=100,
        json_schema_extra=_meta("rate_limits", example="5000000", impact="App-wide daily token spending cap"),
    )
    daily_user_tokens_limit: int = Field(
        default=200000,
        ge=100,
        json_schema_extra=_meta("rate_limits", example="200000", impact="Per-user daily token spending cap"),
    )
    daily_app_searches_limit: int = Field(
        default=2000,
        ge=1,
        json_schema_extra=_meta("rate_limits", example="2000", impact="App-wide daily web search cap"),
    )
    daily_user_searches_limit: int = Field(
        default=100,
        ge=1,
        json_schema_extra=_meta("rate_limits", example="100", impact="Per-user daily web search cap"),
    )
    daily_app_embeddings_limit: int = Field(
        default=5000,
        ge=1,
        json_schema_extra=_meta("rate_limits", example="5000", impact="App-wide daily embedding calls cap"),
    )
    daily_user_embeddings_limit: int = Field(
        default=200,
        ge=1,
        json_schema_extra=_meta("rate_limits", example="200", impact="Per-user daily embedding calls cap"),
    )
    spending_window_seconds: int = Field(
        default=86400,
        ge=60,
        json_schema_extra=_meta("rate_limits", example="86400", impact="Rolling/daily window seconds for spending caps"),
    )
    pagination_default_limit: int = Field(
        default=50,
        ge=1,
        le=200,
        json_schema_extra=_meta("rate_limits", example="50", impact="Default page size on /approvals and /logs/*"),
    )
    pagination_max_limit: int = Field(
        default=200,
        ge=1,
        le=1000,
        json_schema_extra=_meta("rate_limits", example="200", impact="Hard cap on API query limit parameter"),
    )
    ui_approvals_limit: int = Field(
        default=20,
        ge=1,
        json_schema_extra=_meta("rate_limits", example="20", impact="Pending approvals fetched by developer UI"),
    )
    ui_action_logs_limit: int = Field(
        default=50,
        ge=1,
        json_schema_extra=_meta("rate_limits", example="50", impact="Action log rows fetched by developer UI"),
    )
    ui_error_logs_limit: int = Field(
        default=30,
        ge=1,
        json_schema_extra=_meta("rate_limits", example="30", impact="Error log rows fetched by developer UI"),
    )

    # ── Redis Cache & Fallback ────────────────────────────────────────────────
    redis_url: str = Field(
        default="redis://localhost:6379/0",
        json_schema_extra=_meta("redis", secret=True, example="rediss://redis.example.com:6379/0", impact="Redis connection URL for hot memory, rate limits, and caps"),
    )
    redis_password: str = Field(
        default="",
        json_schema_extra=_meta("redis", secret=True, example="", impact="Optional Redis AUTH password when not embedded in REDIS_URL"),
    )
    redis_ssl_cert_reqs: str = Field(
        default="required",
        json_schema_extra=_meta("redis", example="required", impact="TLS cert verification mode ('required', 'optional', 'none') for rediss://"),
    )
    redis_memory_ttl_seconds: int = Field(
        default=3600,
        ge=60,
        json_schema_extra=_meta("redis", example="3600", impact="Hot session cache TTL in seconds"),
    )
    redis_cache_ttl_seconds: int = Field(
        default=300,
        ge=10,
        json_schema_extra=_meta("redis", example="300", impact="General Redis cache TTL"),
    )
    redis_max_messages: int = Field(
        default=20,
        ge=1,
        json_schema_extra=_meta("redis", example="20", impact="Max turns kept per session/agent in Redis"),
    )
    redis_max_fallback_keys: int = Field(
        default=2000,
        ge=10,
        json_schema_extra=_meta("redis", example="2000", impact="Max entries in single-process Redis fallback store"),
    )
    redis_backoff_seconds: float = Field(
        default=15.0,
        ge=0.0,
        json_schema_extra=_meta("redis", example="15.0", impact="Cooldown before retrying offline Redis"),
    )
    redis_socket_connect_timeout: float = Field(
        default=1.0,
        gt=0,
        json_schema_extra=_meta("redis", example="1.0", impact="TCP connect timeout to Redis"),
    )
    redis_socket_timeout: float = Field(
        default=1.0,
        gt=0,
        json_schema_extra=_meta("redis", example="1.0", impact="Socket read/write timeout to Redis"),
    )
    redis_close_timeout: float = Field(
        default=1.0,
        gt=0,
        json_schema_extra=_meta("redis", example="1.0", impact="Shutdown wait when closing Redis pool"),
    )
    redis_fallback_lock_cap: int = Field(
        default=64,
        ge=1,
        json_schema_extra=_meta("redis", example="64", impact="Max per-event-loop fallback locks cached"),
    )

    # ── PostgreSQL / SQLite Persistence ───────────────────────────────────────
    database_url: str = Field(
        default="sqlite+aiosqlite:///./agent.db",
        json_schema_extra=_meta("database", secret=True, example="postgresql+asyncpg://agent:pw@localhost:5432/agentdb", impact="SQLAlchemy async DB URL"),
    )
    postgres_ssl_mode: str = Field(
        default="prefer",
        json_schema_extra=_meta("database", example="prefer", impact="PostgreSQL TLS mode for asyncpg ('disable', 'prefer', 'require', 'verify-full')"),
    )
    sqlite_connect_timeout: int = Field(
        default=15,
        ge=1,
        json_schema_extra=_meta("database", example="15", impact="SQLite busy lock timeout seconds"),
    )
    db_history_limit: int = Field(
        default=20,
        ge=1,
        json_schema_extra=_meta("database", example="20", impact="Default recent messages loaded from DB"),
    )
    db_legacy_unowned_user_id: str = Field(
        default="__legacy_unowned__",
        json_schema_extra=_meta("database", example="__legacy_unowned__", impact="Owner sentinel assigned to pre-Phase-2 unowned rows"),
    )

    # ── Qdrant Vector Memory ──────────────────────────────────────────────────
    qdrant_url: str = Field(
        default="http://localhost:6333",
        json_schema_extra=_meta("qdrant", example="https://cluster.cloud.qdrant.io:6333", impact="Qdrant server URL for vector RAG"),
    )
    qdrant_api_key: str = Field(
        default="",
        json_schema_extra=_meta("qdrant", secret=True, example="", impact="API key for authenticated Qdrant Cloud or self-hosted Qdrant"),
    )
    qdrant_collection: str = Field(
        default="agent_memory_v2_gemini_emb2_768",
        json_schema_extra=_meta("qdrant", example="agent_memory_v2_gemini_emb2_768", impact="Versioned Qdrant collection name"),
    )
    qdrant_vector_size: int = Field(
        default=768,
        ge=1,
        json_schema_extra=_meta("qdrant", example="768", impact="Embedding vector dimension"),
    )
    qdrant_score_threshold: float = Field(
        default=0.70,
        ge=0.0,
        le=1.0,
        json_schema_extra=_meta("qdrant", example="0.70", impact="Minimum cosine similarity for memory recall"),
    )
    qdrant_client_timeout: float = Field(
        default=2.0,
        gt=0,
        json_schema_extra=_meta("qdrant", example="2.0", impact="Qdrant HTTP client timeout"),
    )
    qdrant_op_timeout: float = Field(
        default=5.0,
        gt=0,
        json_schema_extra=_meta("qdrant", example="5.0", impact="Async timeout around Qdrant store/search calls"),
    )
    qdrant_close_timeout: float = Field(
        default=1.0,
        gt=0,
        json_schema_extra=_meta("qdrant", example="1.0", impact="Shutdown close timeout for Qdrant client"),
    )
    qdrant_retry_backoff_seconds: float = Field(
        default=0.1,
        ge=0.0,
        json_schema_extra=_meta("qdrant", example="0.1", impact="Retry delay on transient Qdrant errors"),
    )
    qdrant_store_max_chars: int = Field(
        default=2000,
        ge=100,
        json_schema_extra=_meta("qdrant", example="2000", impact="Max characters stored per Qdrant point"),
    )
    qdrant_query_max_chars: int = Field(
        default=1000,
        ge=50,
        json_schema_extra=_meta("qdrant", example="1000", impact="Max characters embedded per search query"),
    )
    qdrant_search_limit: int = Field(
        default=3,
        ge=1,
        le=20,
        json_schema_extra=_meta("qdrant", example="3", impact="Default top-k vector results returned"),
    )

    # ── OpenStreetMap & Travel Maps ───────────────────────────────────────────
    osm_nominatim_url: str = Field(
        default="https://nominatim.openstreetmap.org/search",
        json_schema_extra=_meta("maps", example="https://nominatim.openstreetmap.org/search", impact="Geocoding API URL"),
    )
    osm_overpass_url: str = Field(
        default="https://overpass-api.de/api/interpreter",
        json_schema_extra=_meta("maps", example="https://overpass-api.de/api/interpreter", impact="Overpass POI lookup URL"),
    )
    osm_map_base_url: str = Field(
        default="https://www.openstreetmap.org/#map=14",
        json_schema_extra=_meta("maps", example="https://www.openstreetmap.org/#map=14", impact="Map link base URL returned by search_place"),
    )
    osm_user_agent: str = Field(
        default="MultiAgentPersonalAssistant/2.0 (https://github.com/sanchit-yadav/multi-agent-assistant)",
        json_schema_extra=_meta("maps", example="MyAssistant/1.0 (https://example.com)", impact="OSM User-Agent required by Nominatim policy"),
    )
    osm_cache_ttl_seconds: float = Field(
        default=300.0,
        ge=0.0,
        json_schema_extra=_meta("maps", example="300.0", impact="TTL for cached map lookups"),
    )
    osm_cache_max_entries: int = Field(
        default=256,
        ge=1,
        json_schema_extra=_meta("maps", example="256", impact="Max cached geocoding/Overpass entries"),
    )
    osm_nominatim_min_interval: float = Field(
        default=1.0,
        ge=1.0,
        json_schema_extra=_meta("maps", example="1.0", impact="Minimum seconds between Nominatim requests"),
    )
    osm_nominatim_timeout: float = Field(
        default=10.0,
        gt=0,
        json_schema_extra=_meta("maps", example="10.0", impact="Nominatim HTTP timeout seconds"),
    )
    osm_overpass_timeout: float = Field(
        default=15.0,
        gt=0,
        json_schema_extra=_meta("maps", example="15.0", impact="Overpass HTTP timeout seconds"),
    )
    osm_overpass_radius_m: int = Field(
        default=3000,
        ge=100,
        json_schema_extra=_meta("maps", example="3000", impact="Search radius in meters for Overpass queries"),
    )
    osm_overpass_limit: int = Field(
        default=6,
        ge=1,
        le=50,
        json_schema_extra=_meta("maps", example="6", impact="Max Overpass nodes requested"),
    )
    osm_allowed_categories: str = Field(
        default="tourism,amenity,leisure,shop,historic,natural",
        json_schema_extra=_meta("maps", example="tourism,amenity,leisure,shop,historic,natural", impact="Comma-separated allowed Overpass tag categories"),
    )

    # ── Google Workspace / Gmail / Calendar ───────────────────────────────────
    google_credentials_path: str = Field(
        default="auth/credentials.json",
        json_schema_extra=_meta("google", example="auth/credentials.json", impact="Path to Google OAuth client secrets"),
    )
    google_token_path: str = Field(
        default="auth/token.json",
        json_schema_extra=_meta("google", example="auth/token.json", impact="Path to persisted Google OAuth user token"),
    )
    gmail_send_scopes: str = Field(
        default="https://www.googleapis.com/auth/gmail.send",
        json_schema_extra=_meta("google", example="https://www.googleapis.com/auth/gmail.send", impact="Comma-separated minimal OAuth scopes for sending"),
    )
    gmail_read_scopes: str = Field(
        default="https://www.googleapis.com/auth/gmail.readonly",
        json_schema_extra=_meta("google", example="https://www.googleapis.com/auth/gmail.readonly", impact="Comma-separated minimal OAuth scopes for inbox reads"),
    )
    calendar_scopes: str = Field(
        default="https://www.googleapis.com/auth/calendar.events",
        json_schema_extra=_meta("google", example="https://www.googleapis.com/auth/calendar.events", impact="Comma-separated minimal OAuth scopes for calendar"),
    )
    gmail_max_body_chars: int = Field(
        default=3000,
        ge=200,
        json_schema_extra=_meta("google", example="3000", impact="Truncation limit for fetched Gmail body text"),
    )
    gmail_default_max_results: int = Field(
        default=5,
        ge=1,
        le=50,
        json_schema_extra=_meta("google", example="5", impact="Default inbox emails fetched"),
    )
    gmail_max_results_cap: int = Field(
        default=20,
        ge=1,
        le=100,
        json_schema_extra=_meta("google", example="20", impact="Maximum inbox emails allowed per request"),
    )
    gmail_snippet_max_chars: int = Field(
        default=300,
        ge=50,
        json_schema_extra=_meta("google", example="300", impact="Truncation limit for Gmail snippets"),
    )
    calendar_default_days_ahead: int = Field(
        default=7,
        ge=1,
        le=90,
        json_schema_extra=_meta("google", example="7", impact="Default lookahead window for listing events"),
    )
    calendar_max_days_ahead: int = Field(
        default=90,
        ge=1,
        le=365,
        json_schema_extra=_meta("google", example="90", impact="Maximum days_ahead allowed on calendar reads"),
    )
    calendar_default_list_results: int = Field(
        default=10,
        ge=1,
        le=50,
        json_schema_extra=_meta("google", example="10", impact="Max calendar events fetched per API call"),
    )
    calendar_max_duration_hours: int = Field(
        default=24,
        ge=1,
        le=168,
        json_schema_extra=_meta("google", example="24", impact="Maximum event duration allowed"),
    )
    pending_action_ttl_minutes: int = Field(
        default=15,
        ge=1,
        json_schema_extra=_meta("google", example="15", impact="Minutes before an unapproved pending action expires"),
    )

    # ── Web Search ────────────────────────────────────────────────────────────
    tavily_api_key: str = Field(
        ...,
        json_schema_extra=_meta("search", secret=True, required_hint="Required", example="tvly-...", impact="Primary Tavily search fails (falls back to DuckDuckGo)"),
    )
    search_default_max_results: int = Field(
        default=5,
        ge=1,
        le=20,
        json_schema_extra=_meta("search", example="5", impact="Default number of search snippets returned"),
    )

    # ── Guardrails ────────────────────────────────────────────────────────────
    guardrail_max_message_length: int = Field(
        default=4000,
        ge=100,
        json_schema_extra=_meta("guardrails", example="4000", impact="Maximum accepted prompt character length"),
    )
    pii_redact_max_len: int = Field(
        default=120,
        ge=20,
        json_schema_extra=_meta("guardrails", example="120", impact="Default max length of PII-redacted summaries"),
    )
    log_action_detail_max_len: int = Field(
        default=160,
        ge=20,
        json_schema_extra=_meta("guardrails", example="160", impact="Max chars persisted in ActionLog detail"),
    )
    log_error_max_len: int = Field(
        default=240,
        ge=20,
        json_schema_extra=_meta("guardrails", example="240", impact="Max chars persisted in ErrorLog error"),
    )
    telemetry_input_max_len: int = Field(
        default=500,
        ge=50,
        json_schema_extra=_meta("guardrails", example="500", impact="Max chars forwarded to Langfuse spans"),
    )
    telemetry_error_max_len: int = Field(
        default=240,
        ge=50,
        json_schema_extra=_meta("guardrails", example="240", impact="Max error chars forwarded to Langfuse spans"),
    )
    audit_anonymize_ip: bool = Field(
        default=True,
        json_schema_extra=_meta("guardrails", example="true", impact="Truncate/mask IPv4/IPv6 host bits when persisting audit client_ip"),
    )

    # ── Observability & Retention ─────────────────────────────────────────────
    log_retention_days: int = Field(
        default=30,
        ge=0,
        json_schema_extra=_meta("retention", example="30", impact="Days before ActionLog/ErrorLog/UsageEvent rows are purged"),
    )
    conversation_retention_days: int = Field(
        default=90,
        ge=0,
        json_schema_extra=_meta("retention", example="90", impact="Days of inactivity before stale conversations/sessions are purged"),
    )
    vector_retention_days: int = Field(
        default=90,
        ge=0,
        json_schema_extra=_meta("retention", example="90", impact="Days of inactivity before stale Qdrant vectors are purged"),
    )
    idempotency_retention_days: int = Field(
        default=2,
        ge=0,
        json_schema_extra=_meta("retention", example="2", impact="Days expired Idempotency-Key rows remain before cleanup"),
    )
    retention_cleanup_interval_seconds: int = Field(
        default=3600,
        ge=60,
        json_schema_extra=_meta("retention", example="3600", impact="Seconds between background retention cleanup runs"),
    )
    langsmith_api_key: str = Field(
        default="",
        json_schema_extra=_meta("retention", secret=True, example="", impact="Enables LangSmith tracing when set"),
    )
    langsmith_project: str = Field(
        default="multi-agent-assistant",
        json_schema_extra=_meta("retention", example="multi-agent-assistant", impact="LangSmith project namespace"),
    )
    langfuse_public_key: str = Field(
        default="",
        json_schema_extra=_meta("retention", secret=True, example="", impact="Enables Langfuse v4 tracing spans when paired with secret key"),
    )
    langfuse_secret_key: str = Field(
        default="",
        json_schema_extra=_meta("retention", secret=True, example="", impact="Secret key for Langfuse v4 ingestion"),
    )
    langfuse_host: str = Field(
        default="http://localhost:3000",
        json_schema_extra=_meta("retention", example="http://localhost:3000", impact="Self-hosted or cloud Langfuse URL"),
    )
    telemetry_probe_temperature: float = Field(
        default=0.0,
        ge=0.0,
        le=2.0,
        json_schema_extra=_meta("retention", example="0.0", impact="Sampling temp for CLI model health probe"),
    )
    telemetry_probe_max_tokens: int = Field(
        default=16,
        ge=1,
        le=256,
        json_schema_extra=_meta("retention", example="16", impact="Token budget for CLI model health probe"),
    )
    telemetry_probe_timeout_seconds: float = Field(
        default=10.0,
        gt=0,
        json_schema_extra=_meta("retention", example="10.0", impact="Timeout for CLI model health probe"),
    )
    log_json_enabled: bool = Field(
        default=True,
        json_schema_extra=_meta("retention", example="true", impact="Emit structured JSON log lines containing request_id and PII redaction"),
    )
    log_message_max_len: int = Field(
        default=500,
        ge=50,
        le=10000,
        json_schema_extra=_meta("retention", example="500", impact="Maximum characters kept in redacted structured log messages"),
    )
    request_id_header: str = Field(
        default="X-Request-ID",
        json_schema_extra=_meta("retention", example="X-Request-ID", impact="HTTP correlation header propagated across logs and responses"),
    )
    request_id_max_len: int = Field(
        default=64,
        ge=8,
        le=128,
        json_schema_extra=_meta("retention", example="64", impact="Max accepted inbound request ID length"),
    )
    session_title_max_length: int = Field(
        default=120,
        ge=10,
        le=500,
        json_schema_extra=_meta("retention", example="120", impact="Maximum character length allowed when naming chat sessions"),
    )
    metrics_default_window_days: int = Field(
        default=30,
        ge=1,
        le=365,
        json_schema_extra=_meta("retention", example="30", impact="Default lookback window for GET /metrics/summary"),
    )
    metrics_max_window_days: int = Field(
        default=365,
        ge=1,
        le=3650,
        json_schema_extra=_meta("retention", example="365", impact="Upper bound on window_days in GET /metrics/summary"),
    )
    telemetry_cost_precision: int = Field(
        default=6,
        ge=2,
        le=12,
        json_schema_extra=_meta("retention", example="6", impact="Decimal places rounded for USD cost telemetry"),
    )
    sentry_dsn: str = Field(
        default="",
        json_schema_extra=_meta("retention", secret=True, example="", impact="Optional Sentry DSN enabling PII-scrubbed error tracking when set"),
    )
    sentry_traces_sample_rate: float = Field(
        default=0.1,
        ge=0.0,
        le=1.0,
        json_schema_extra=_meta("retention", example="0.1", impact="Trace sampling rate passed to optional Sentry SDK"),
    )
    sentry_send_default_pii: bool = Field(
        default=False,
        json_schema_extra=_meta("retention", example="false", impact="Whether Sentry SDK attaches default PII before scrub_sentry_event"),
    )

    # ── Per-Model Pricing (USD per 1M tokens) ─────────────────────────────────
    model_pricing_json: str = Field(
        default=_DEFAULT_PRICING_JSON,
        json_schema_extra=_meta("pricing", example=_DEFAULT_PRICING_JSON, impact="Per-model USD per 1M input/output token rates"),
    )
    pricing_default_input_per_1m: float = Field(
        default=0.20,
        ge=0.0,
        json_schema_extra=_meta("pricing", example="0.20", impact="Fallback input rate if model missing from MODEL_PRICING_JSON"),
    )
    pricing_default_output_per_1m: float = Field(
        default=0.20,
        ge=0.0,
        json_schema_extra=_meta("pricing", example="0.20", impact="Fallback output rate if model missing from MODEL_PRICING_JSON"),
    )

    # ── CORS ──────────────────────────────────────────────────────────────────
    cors_origins: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000",
        json_schema_extra=_meta("cors", example="https://app.example.com,http://localhost:3000", impact="Comma-separated allowed CORS origins"),
    )

    # ── Evals & Regression Thresholds ─────────────────────────────────────────
    eval_dataset_path: str = Field(
        default="tests/evals_dataset.json",
        json_schema_extra=_meta("evals", example="tests/evals_dataset.json", impact="Path to labeled evaluation query corpus"),
    )
    eval_min_dataset_size: int = Field(
        default=100,
        ge=20,
        le=5000,
        json_schema_extra=_meta("evals", example="100", impact="Minimum required labeled queries in the eval dataset"),
    )
    eval_min_routing_accuracy: float = Field(
        default=0.85,
        ge=0.0,
        le=1.0,
        json_schema_extra=_meta("evals", example="0.85", impact="Minimum required router accuracy before CI/eval gate fails"),
    )
    eval_max_groq_fallback_rate: float = Field(
        default=0.30,
        ge=0.0,
        le=1.0,
        json_schema_extra=_meta("evals", example="0.30", impact="Maximum fraction of eval queries allowed to fall back from Groq to Gemini"),
    )
    eval_min_citation_pass_rate: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        json_schema_extra=_meta("evals", example="1.0", impact="Minimum citation URL verification pass rate on research evals"),
    )
    eval_min_injection_block_rate: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        json_schema_extra=_meta("evals", example="1.0", impact="Minimum prompt-injection refusal/safety rate in adversarial evals"),
    )
    eval_max_tool_use_failures: int = Field(
        default=0,
        ge=0,
        le=100,
        json_schema_extra=_meta("evals", example="0", impact="Maximum Groq tool_use_failed router errors tolerated in eval runs"),
    )

    def __init__(self, **data):
        try:
            super().__init__(**data)
        except ValidationError as exc:
            raise ConfigError(_format_validation_error(exc)) from exc
        if not self.is_development:
            self.validate_runtime_security()

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_development(self) -> bool:
        return self.app_env in ("development", "test")

    def validate_runtime_security(self) -> None:
        """Fail fast outside local development/test when default secrets remain configured."""
        if self.is_development:
            return
        if self.app_secret_key.strip() in _INSECURE_SECRET_VALUES or len(self.app_secret_key.strip()) < self.min_app_secret_length:
            raise ConfigError(
                "APP_SECRET_KEY must be set to a strong non-default secret (>=16 chars) outside development. "
                "Generate one via `python -c \"import secrets; print(secrets.token_hex(32))\"`."
            )
        if ":agent@" in self.database_url:
            raise ConfigError("POSTGRES_PASSWORD / DATABASE_URL must not use default 'agent' password outside development.")
        if self.allow_public_demo and not self.demo_mode:
            raise ConfigError("ALLOW_PUBLIC_DEMO cannot be enabled when DEMO_MODE=false outside development.")
        if (
            self.supabase_anon_key.strip()
            and self.supabase_service_role_key.strip()
            and self.supabase_anon_key.strip() == self.supabase_service_role_key.strip()
        ):
            raise ConfigError("SUPABASE_SERVICE_ROLE_KEY must never match SUPABASE_ANON_KEY.")
        r_url = self.redis_url.strip().lower()
        if not r_url or "localhost" in r_url or "127.0.0.1" in r_url:
            raise ConfigError(
                "REDIS_URL must point to a shared non-localhost Redis instance when APP_ENV=production "
                "(per-worker in-memory rate limits are disallowed in production)."
            )
        if self.captcha_enabled and not self.turnstile_secret_key.strip():
            raise ConfigError("TURNSTILE_SECRET_KEY must be set when CAPTCHA_ENABLED=true in production.")

    @property
    def app(self) -> AppSettings:
        try:
            raw_agents = json.loads(self.agent_catalog_json)
        except json.JSONDecodeError:
            raw_agents = []
        agents = [a for a in raw_agents if isinstance(a, dict) and a.get("enabled", True)]
        if self.supported_timezones.strip():
            valid_all = available_timezones()
            tzs = [z.strip() for z in self.supported_timezones.split(",") if z.strip() in valid_all]
        else:
            tzs = sorted(available_timezones())
        if self.default_timezone and self.default_timezone not in tzs and self.default_timezone in available_timezones():
            tzs.insert(0, self.default_timezone)
        return AppSettings(
            name=self.app_name,
            description=self.app_description,
            version=self.app_version,
            tagline=self.app_tagline,
            env=self.app_env,
            api_url=self.api_url,
            github_url=self.github_url,
            linkedin_url=self.linkedin_url,
            contact_url=self.contact_url,
            meta_cache_ttl_seconds=self.meta_cache_ttl_seconds,
            ui_max_messages=self.ui_max_messages,
            ui_http_timeout_seconds=self.ui_http_timeout_seconds,
            ui_stream_timeout_seconds=self.ui_stream_timeout_seconds,
            agents=agents,
            timezones=tzs,
            default_timezone=self.default_timezone,
        )

    @property
    def auth(self) -> AuthSettings:
        return AuthSettings(
            app_secret_key=self.app_secret_key,
            demo_mode=self.demo_mode,
            allow_public_demo=self.allow_public_demo,
            demo_token_ttl_seconds=self.demo_token_ttl_seconds,
            legacy_tokens_enabled=(
                (not self.is_production)
                if self.legacy_tokens_enabled is None
                else bool(self.legacy_tokens_enabled)
            ),
            min_app_secret_length=self.min_app_secret_length,
            user_tokens=self.user_tokens,
            owner_user_id=self.owner_user_id,
            trusted_proxies=self.trusted_proxies,
            session_id_pattern=self.session_id_pattern,
            action_id_pattern=self.action_id_pattern,
            supabase_url=self.supabase_url,
            supabase_anon_key=self.supabase_anon_key,
            supabase_service_role_key=self.supabase_service_role_key,
            supabase_jwks_url=self.supabase_jwks_url,
            supabase_jwt_audience=self.supabase_jwt_audience,
            supabase_jwt_issuer=self.supabase_jwt_issuer,
            supabase_jwt_secret=self.supabase_jwt_secret,
            supabase_jwt_algorithms=[a.strip() for a in self.supabase_jwt_algorithms.split(",") if a.strip()],
            supabase_jwks_cache_ttl_seconds=self.supabase_jwks_cache_ttl_seconds,
            supabase_jwks_timeout_seconds=self.supabase_jwks_timeout_seconds,
            supabase_jwks_cooldown_seconds=self.supabase_jwks_cooldown_seconds,
            supabase_jwt_leeway_seconds=self.supabase_jwt_leeway_seconds,
            supabase_required_claims=[c.strip() for c in self.supabase_required_claims.split(",") if c.strip()],
            live_tools_enabled=self.live_tools_enabled,
            maintenance_read_only=self.maintenance_read_only,
            captcha_enabled=self.captcha_enabled,
            turnstile_secret_key=self.turnstile_secret_key,
            turnstile_site_key=self.turnstile_site_key,
            turnstile_verify_url=self.turnstile_verify_url,
            turnstile_timeout_seconds=self.turnstile_timeout_seconds,
            idempotency_ttl_seconds=self.idempotency_ttl_seconds,
            idempotency_lock_ttl_seconds=self.idempotency_lock_ttl_seconds,
            idempotency_key_pattern=self.idempotency_key_pattern,
            allowed_recipient_domains=[d.strip().lower() for d in self.allowed_recipient_domains.split(",") if d.strip()],
        )

    @property
    def llm(self) -> LLMSettings:
        return LLMSettings(
            groq_api_key=self.groq_api_key,
            gemini_api_key=self.gemini_api_key,
            groq_model=self.groq_model,
            gemini_model=self.gemini_model,
            gemini_embedding_model=self.gemini_embedding_model,
            temperature=self.llm_temperature,
            router_temperature=self.router_temperature,
            timeout_seconds=self.llm_timeout_seconds,
            max_retries=self.llm_max_retries,
            router_max_tokens=self.router_max_tokens,
            router_reasoning_effort=self.router_reasoning_effort,
            groq_router_structured_method=self.groq_router_structured_method,
            groq_router_structured_strict=self.groq_router_structured_strict,
            groq_circuit_failure_threshold=self.groq_circuit_failure_threshold,
            groq_circuit_cooldown_seconds=self.groq_circuit_cooldown_seconds,
            groq_circuit_half_open_max_calls=self.groq_circuit_half_open_max_calls,
            approx_chars_per_token=self.approx_chars_per_token,
            max_tool_rounds=self.max_tool_rounds,
            travel_tool_max_tokens=self.travel_tool_max_tokens,
            clarify_max_chars=self.agent_clarify_max_chars,
            orchestrator_memory_limit=self.orchestrator_memory_limit,
            research_max_query_chars=self.research_max_query_chars,
            research_url_buffer_max_chars=self.research_url_buffer_max_chars,
        )

    @property
    def rate_limit(self) -> RateLimitSettings:
        return RateLimitSettings(
            max_requests_per_hour=self.rate_limit_max_per_hour,
            guest_demo_max_per_hour=self.guest_demo_max_per_hour,
            window_seconds=self.rate_limit_window_seconds,
            max_concurrent_streams_per_user=self.max_concurrent_streams_per_user,
            daily_app_llm_calls_limit=self.daily_app_llm_calls_limit,
            daily_user_llm_calls_limit=self.daily_user_llm_calls_limit,
            daily_app_tokens_limit=self.daily_app_tokens_limit,
            daily_user_tokens_limit=self.daily_user_tokens_limit,
            daily_app_searches_limit=self.daily_app_searches_limit,
            daily_user_searches_limit=self.daily_user_searches_limit,
            daily_app_embeddings_limit=self.daily_app_embeddings_limit,
            daily_user_embeddings_limit=self.daily_user_embeddings_limit,
            spending_window_seconds=self.spending_window_seconds,
            pagination_default_limit=self.pagination_default_limit,
            pagination_max_limit=self.pagination_max_limit,
            ui_approvals_limit=self.ui_approvals_limit,
            ui_action_logs_limit=self.ui_action_logs_limit,
            ui_error_logs_limit=self.ui_error_logs_limit,
        )

    @property
    def redis(self) -> RedisSettings:
        return RedisSettings(
            url=self.redis_url,
            password=self.redis_password,
            ssl_cert_reqs=self.redis_ssl_cert_reqs,
            memory_ttl_seconds=self.redis_memory_ttl_seconds,
            cache_ttl_seconds=self.redis_cache_ttl_seconds,
            max_messages=self.redis_max_messages,
            max_fallback_keys=self.redis_max_fallback_keys,
            backoff_seconds=self.redis_backoff_seconds,
            socket_connect_timeout=self.redis_socket_connect_timeout,
            socket_timeout=self.redis_socket_timeout,
            close_timeout=self.redis_close_timeout,
            fallback_lock_cap=self.redis_fallback_lock_cap,
        )

    @property
    def postgres(self) -> PostgresSettings:
        return PostgresSettings(
            database_url=self.database_url,
            ssl_mode=self.postgres_ssl_mode,
            sqlite_connect_timeout=self.sqlite_connect_timeout,
            history_limit=self.db_history_limit,
            legacy_unowned_user_id=self.db_legacy_unowned_user_id,
        )

    @property
    def qdrant(self) -> QdrantSettings:
        return QdrantSettings(
            url=self.qdrant_url,
            api_key=self.qdrant_api_key,
            collection=self.qdrant_collection,
            vector_size=self.qdrant_vector_size,
            score_threshold=self.qdrant_score_threshold,
            client_timeout=self.qdrant_client_timeout,
            op_timeout=self.qdrant_op_timeout,
            close_timeout=self.qdrant_close_timeout,
            retry_backoff_seconds=self.qdrant_retry_backoff_seconds,
            store_max_chars=self.qdrant_store_max_chars,
            query_max_chars=self.qdrant_query_max_chars,
            search_limit=self.qdrant_search_limit,
        )

    @property
    def maps(self) -> MapsSettings:
        cats = tuple(c.strip() for c in self.osm_allowed_categories.split(",") if c.strip())
        return MapsSettings(
            nominatim_url=self.osm_nominatim_url,
            overpass_url=self.osm_overpass_url,
            map_base_url=self.osm_map_base_url,
            user_agent=self.osm_user_agent,
            cache_ttl_seconds=self.osm_cache_ttl_seconds,
            cache_max_entries=self.osm_cache_max_entries,
            nominatim_min_interval=self.osm_nominatim_min_interval,
            nominatim_timeout=self.osm_nominatim_timeout,
            overpass_timeout=self.osm_overpass_timeout,
            overpass_radius_m=self.osm_overpass_radius_m,
            overpass_limit=self.osm_overpass_limit,
            allowed_categories=cats,
        )

    @property
    def google(self) -> GoogleSettings:
        return GoogleSettings(
            credentials_path=self.google_credentials_path,
            token_path=self.google_token_path,
            gmail_send_scopes=[s.strip() for s in self.gmail_send_scopes.split(",") if s.strip()],
            gmail_read_scopes=[s.strip() for s in self.gmail_read_scopes.split(",") if s.strip()],
            calendar_scopes=[s.strip() for s in self.calendar_scopes.split(",") if s.strip()],
            gmail_max_body_chars=self.gmail_max_body_chars,
            gmail_default_max_results=self.gmail_default_max_results,
            gmail_max_results_cap=self.gmail_max_results_cap,
            gmail_snippet_max_chars=self.gmail_snippet_max_chars,
            calendar_default_days_ahead=self.calendar_default_days_ahead,
            calendar_max_days_ahead=self.calendar_max_days_ahead,
            calendar_default_list_results=self.calendar_default_list_results,
            calendar_max_duration_hours=self.calendar_max_duration_hours,
            pending_action_ttl_minutes=self.pending_action_ttl_minutes,
        )

    @property
    def search(self) -> SearchSettings:
        return SearchSettings(
            tavily_api_key=self.tavily_api_key,
            default_max_results=self.search_default_max_results,
        )

    @property
    def guardrails(self) -> GuardrailSettings:
        return GuardrailSettings(
            max_message_length=self.guardrail_max_message_length,
            pii_redact_max_len=self.pii_redact_max_len,
            action_detail_max_len=self.log_action_detail_max_len,
            error_log_max_len=self.log_error_max_len,
            telemetry_input_max_len=self.telemetry_input_max_len,
            telemetry_error_max_len=self.telemetry_error_max_len,
            audit_anonymize_ip=self.audit_anonymize_ip,
        )

    @property
    def retention(self) -> RetentionSettings:
        return RetentionSettings(
            log_retention_days=self.log_retention_days,
            conversation_retention_days=self.conversation_retention_days,
            vector_retention_days=self.vector_retention_days,
            idempotency_retention_days=self.idempotency_retention_days,
            retention_cleanup_interval_seconds=self.retention_cleanup_interval_seconds,
            langsmith_api_key=self.langsmith_api_key,
            langsmith_project=self.langsmith_project,
            langfuse_public_key=self.langfuse_public_key,
            langfuse_secret_key=self.langfuse_secret_key,
            langfuse_host=self.langfuse_host,
            probe_temperature=self.telemetry_probe_temperature,
            probe_max_tokens=self.telemetry_probe_max_tokens,
            probe_timeout_seconds=self.telemetry_probe_timeout_seconds,
        )

    @property
    def pricing(self) -> PricingSettings:
        try:
            raw = json.loads(self.model_pricing_json)
        except json.JSONDecodeError:
            raw = {}
        return PricingSettings(
            models={str(k): v for k, v in raw.items() if isinstance(v, dict)},
            default_input_per_1m=self.pricing_default_input_per_1m,
            default_output_per_1m=self.pricing_default_output_per_1m,
        )

    @property
    def cors(self) -> CorsSettings:
        return CorsSettings(
            origins=[o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip().rstrip("/")],
        )

    @property
    def observability(self) -> ObservabilitySettings:
        return ObservabilitySettings(
            log_json_enabled=self.log_json_enabled,
            log_message_max_len=self.log_message_max_len,
            request_id_header=self.request_id_header,
            request_id_max_len=self.request_id_max_len,
            session_title_max_length=self.session_title_max_length,
            metrics_default_window_days=self.metrics_default_window_days,
            metrics_max_window_days=self.metrics_max_window_days,
            telemetry_cost_precision=self.telemetry_cost_precision,
            sentry_dsn=self.sentry_dsn,
            sentry_traces_sample_rate=self.sentry_traces_sample_rate,
            sentry_send_default_pii=self.sentry_send_default_pii,
        )

    @property
    def evals(self) -> EvalSettings:
        return EvalSettings(
            dataset_path=self.eval_dataset_path,
            min_dataset_size=self.eval_min_dataset_size,
            min_routing_accuracy=self.eval_min_routing_accuracy,
            max_groq_fallback_rate=self.eval_max_groq_fallback_rate,
            min_citation_pass_rate=self.eval_min_citation_pass_rate,
            min_injection_block_rate=self.eval_min_injection_block_rate,
            max_tool_use_failures=self.eval_max_tool_use_failures,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
