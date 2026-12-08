import type { Page } from "@playwright/test";

export const MOCK_META = {
  app_name: "Multi-Agent Assistant",
  app_description: "Orchestrated Email, Research, Calendar, and Travel workflows with human-in-the-loop approvals.",
  app_version: "2.1.0",
  app_tagline: "Specialized AI Agents With Safe Approvals",
  agents: [
    { key: "email", label: "Email Agent", icon: "Mail", description: "Draft and review email messages." },
    { key: "research", label: "Research Agent", icon: "Search", description: "Search web sources with citations." },
    { key: "calendar", label: "Calendar Agent", icon: "Calendar", description: "Manage events and schedules." },
    { key: "travel", label: "Travel Agent", icon: "Compass", description: "Plan trips and nearby places." },
  ],
  modes: ["auto", "collaborate", "email", "research", "calendar", "travel"],
  timezones: ["UTC", "Asia/Kolkata", "America/New_York"],
  default_timezone: "UTC",
  models: {
    groq_model: "openai/gpt-oss-120b",
    gemini_model: "gemini-3.5-flash-lite",
    gemini_embedding_model: "gemini-embedding-2-preview",
  },
  limits: {
    max_message_length: 4000,
    ui_max_messages: 40,
    rate_limit_max_per_hour: 60,
    rate_limit_window_seconds: 3600,
    pagination_default_limit: 20,
    pagination_max_limit: 50,
    pending_action_ttl_minutes: 15,
    max_concurrent_streams_per_user: 2,
    daily_app_llm_calls_limit: 2000,
    daily_user_llm_calls_limit: 100,
    daily_app_tokens_limit: 2000000,
    daily_user_tokens_limit: 150000,
    daily_app_searches_limit: 500,
    daily_user_searches_limit: 30,
    daily_app_embeddings_limit: 2000,
    daily_user_embeddings_limit: 200,
  },
  features: {
    demo_mode: true,
    guest_demo_enabled: true,
    live_tools_enabled: false,
    maintenance_read_only: false,
    captcha_enabled: false,
    turnstile_site_key: "",
  },
  links: {
    github_url: "",
    linkedin_url: "",
    contact_url: "",
  },
};

export async function installApiMocks(page: Page) {
  const initialAction = {
    id: "act_demo_001",
    session_id: "sess_e2e_001",
    agent: "email",
    action_type: "send_email",
    payload: {
      to: "team@example.com",
      subject: "Tomorrow Sync",
      body: "See you tomorrow at 10:00 UTC.",
    },
    preview: "Send email to team@example.com — Subject: Tomorrow Sync",
    status: "pending",
    result_text: "",
    request_id: "req_e2e_1",
    client_ip: "127.0.0.1",
    created_at: "2026-12-08T05:00:00Z",
    expires_at: "2026-12-08T05:15:00Z",
  };

  let currentAction = { ...initialAction };
  let hasStreamed = false;

  await page.route("**/meta", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(MOCK_META),
    });
  });

  await page.route("**/health", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "ok",
        env: "test",
        services: { postgres: "ok", redis: "ok", qdrant: "ok", groq: "ok" },
      }),
    });
  });

  await page.route("**/auth/demo", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        token: "demo_e2e_signed_token",
        user_id: "demo_guest_e2e",
        is_demo: true,
        is_owner: false,
      }),
    });
  });

  await page.route("**/auth/me", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        user_id: "demo_guest_e2e",
        is_owner: false,
        is_demo: true,
        auth_method: "demo",
      }),
    });
  });

  await page.route("**/sessions?**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        sessions: hasStreamed
          ? [
              {
                session_id: "sess_e2e_001",
                title: "Tomorrow Sync",
                message_count: 2,
                agents_used: ["email"],
                created_at: "2026-12-08T05:00:00Z",
                last_message_at: "2026-12-08T05:00:05Z",
              },
            ]
          : [],
        total: hasStreamed ? 1 : 0,
        limit: 25,
        offset: 0,
        has_more: false,
      }),
    });
  });

  await page.route("**/approvals?**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(hasStreamed ? [currentAction] : []),
    });
  });

  await page.route("**/approvals/*/approve", async (route) => {
    currentAction = {
      ...currentAction,
      status: "executed",
      result_text: "[DEMO] Simulated email queued for team@example.com.",
    };
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(currentAction),
    });
  });

  await page.route("**/approvals/*/cancel", async (route) => {
    currentAction = {
      ...currentAction,
      status: "cancelled",
      result_text: "Cancelled by user.",
    };
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(currentAction),
    });
  });

  await page.route("**/logs/actions?**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(
        hasStreamed
          ? [
              {
                agent: "email",
                action: "propose_send_email",
                detail: "Queued demo email draft for approval",
                status: "success",
                request_id: "req_e2e_1",
                timestamp: "2026-12-08T05:00:02Z",
              },
            ]
          : []
      ),
    });
  });

  await page.route("**/logs/errors?**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([]),
    });
  });

  await page.route("**/usage/caps", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        date_utc: "2026-12-08",
        app_capped: false,
        metrics: {
          llm_calls: { user_used: hasStreamed ? 1 : 0, user_limit: 100, app_used: 12, app_limit: 2000 },
          tokens: { user_used: hasStreamed ? 420 : 0, user_limit: 150000, app_used: 9500, app_limit: 2000000 },
        },
      }),
    });
  });

  await page.route("**/metrics/summary?**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        window_days: 7,
        total_requests: hasStreamed ? 1 : 0,
        fallback_count: 0,
        fallback_rate: 0,
        total_input_tokens: hasStreamed ? 310 : 0,
        total_output_tokens: hasStreamed ? 110 : 0,
        total_tokens: hasStreamed ? 420 : 0,
        total_cost_usd: hasStreamed ? 0.00012 : 0,
        has_estimated_tokens: false,
        actual_requests_count: hasStreamed ? 1 : 0,
        estimated_requests_count: 0,
        by_agent: hasStreamed
          ? {
              email: {
                request_count: 1,
                success_count: 1,
                fallback_count: 0,
                fallback_rate: 0,
                avg_latency_ms: 412,
                p50_latency_ms: 412,
                p95_latency_ms: 412,
                p99_latency_ms: 412,
                input_tokens: 310,
                output_tokens: 110,
                total_tokens: 420,
                cost_usd: 0.00012,
                tokens_estimated_count: 0,
              },
            }
          : {},
      }),
    });
  });

  await page.route("**/chat/stream", async (route) => {
    hasStreamed = true;
    const sseFrames = [
      { type: "routing" },
      { type: "agent_start", agent: "email", agent_name: "Email Agent" },
      { type: "token", token: "I drafted the email to team@example.com for your review." },
      { type: "pending_action", pending_action: currentAction },
      {
        type: "done",
        step1_agent: "email",
        provider: "groq",
        latency_ms: 412,
        pending_actions: [currentAction],
      },
    ];
    const body = sseFrames.map((f) => `data: ${JSON.stringify(f)}\n\n`).join("");
    await route.fulfill({
      status: 200,
      contentType: "text/event-stream",
      headers: { "Cache-Control": "no-cache" },
      body,
    });
  });
}
