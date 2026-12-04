export interface AgentMeta {
  key: string;
  label: string;
  icon: string;
  description: string;
}

export interface ModelsMeta {
  groq_model: string;
  gemini_model: string;
  gemini_embedding_model: string;
}

export interface LimitsMeta {
  max_message_length: number;
  ui_max_messages: number;
  rate_limit_max_per_hour: number;
  rate_limit_window_seconds: number;
  pagination_default_limit: number;
  pagination_max_limit: number;
  pending_action_ttl_minutes: number;
  max_concurrent_streams_per_user: number;
  daily_app_llm_calls_limit: number;
  daily_user_llm_calls_limit: number;
  daily_app_tokens_limit: number;
  daily_user_tokens_limit: number;
  daily_app_searches_limit: number;
  daily_user_searches_limit: number;
  daily_app_embeddings_limit: number;
  daily_user_embeddings_limit: number;
}

export interface FeaturesMeta {
  demo_mode: boolean;
  guest_demo_enabled: boolean;
  live_tools_enabled: boolean;
  maintenance_read_only: boolean;
  captcha_enabled: boolean;
  turnstile_site_key: string;
}

export interface LinksMeta {
  github_url: string;
  linkedin_url: string;
  contact_url: string;
}

export interface MetaResponse {
  app_name: string;
  app_description: string;
  app_version: string;
  app_tagline: string;
  agents: AgentMeta[];
  modes: string[];
  timezones: string[];
  default_timezone: string;
  models: ModelsMeta;
  limits: LimitsMeta;
  features: FeaturesMeta;
  links: LinksMeta;
}

export interface HealthResponse {
  status: "ok" | "degraded" | "error" | string;
  env: string;
  services: Record<string, string>;
}

export interface AuthMeResponse {
  user_id: string;
  is_owner: boolean;
  is_demo: boolean;
  auth_method: "supabase" | "demo" | "token" | string;
}

export interface DemoAuthResponse {
  token: string;
  user_id: string;
  is_demo: boolean;
  is_owner: boolean;
}

export interface PendingActionOut {
  id: string;
  session_id: string;
  agent: string;
  action_type: string;
  payload: Record<string, unknown>;
  preview: string;
  status: "pending" | "executing" | "executed" | "cancelled" | "failed" | "expired" | string;
  result_text: string;
  request_id: string;
  client_ip: string;
  created_at: string;
  expires_at: string;
}

export interface SessionSummary {
  session_id: string;
  title: string;
  message_count: number;
  agents_used: string[];
  created_at: string;
  last_message_at: string;
}

export interface SessionListResponse {
  sessions: SessionSummary[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface SessionMessage {
  id: number;
  agent: string;
  role: "user" | "assistant" | string;
  content: string;
  created_at: string;
}

export interface SessionMemoryResponse {
  session_id: string;
  title: string;
  total: number;
  limit: number;
  offset: number;
  messages: SessionMessage[];
}

export interface ActionLogItem {
  agent: string;
  action: string;
  detail: string;
  status: string;
  request_id?: string;
  client_ip?: string;
  timestamp: string;
}

export interface ErrorLogItem {
  agent: string;
  provider: string;
  error: string;
  fallback: string;
  resolved: boolean;
  timestamp: string;
}

export interface AgentMetricsOut {
  request_count: number;
  success_count: number;
  fallback_count: number;
  fallback_rate: number;
  avg_latency_ms: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  p99_latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  cost_usd: number;
  tokens_estimated_count: number;
}

export interface MetricsSummaryResponse {
  window_days: number;
  total_requests: number;
  fallback_count: number;
  fallback_rate: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_tokens: number;
  total_cost_usd: number;
  has_estimated_tokens: boolean;
  actual_requests_count: number;
  estimated_requests_count: number;
  by_agent: Record<string, AgentMetricsOut>;
}

export interface UsageCapMetric {
  user_used: number;
  user_limit: number;
  app_used: number;
  app_limit: number;
}

export interface UsageCapsResponse {
  date_utc: string;
  app_capped: boolean;
  metrics: Record<string, UsageCapMetric>;
}

export interface AccountExportResponse {
  exported_at: string;
  account: AuthMeResponse;
  sessions: SessionSummary[];
  messages: Array<Record<string, unknown>>;
  pending_actions: Array<Record<string, unknown>>;
  action_logs: Array<Record<string, unknown>>;
  error_logs: Array<Record<string, unknown>>;
  usage_events: Array<Record<string, unknown>>;
}

export interface AccountDeleteResponse {
  message: string;
  partial_failure: boolean;
  deleted: Record<string, unknown>;
  errors: Record<string, string>;
}

export interface StreamEventPayload {
  type: "routing" | "agent_start" | "token" | "collab_handoff" | "pending_action" | "done" | "error" | string;
  step?: number;
  agent?: string;
  agent_name?: string;
  token?: string;
  detail?: string;
  provider?: string;
  latency_ms?: number;
  collaborated?: boolean;
  step1_agent?: string | null;
  step2_agent?: string | null;
  pending_action?: PendingActionOut;
  pending_actions?: PendingActionOut[];
}
