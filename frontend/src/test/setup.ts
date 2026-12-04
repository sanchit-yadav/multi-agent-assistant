import { vi } from "vitest";

Object.assign(process.env, {
  NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000",
  NEXT_PUBLIC_SUPABASE_URL: process.env.NEXT_PUBLIC_SUPABASE_URL || "",
  NEXT_PUBLIC_SUPABASE_ANON_KEY: process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || "",
  NEXT_PUBLIC_REQUIRE_SUPABASE_AUTH: process.env.NEXT_PUBLIC_REQUIRE_SUPABASE_AUTH || "false",
  NEXT_PUBLIC_AUTH_STORAGE_KEY: process.env.NEXT_PUBLIC_AUTH_STORAGE_KEY || "ma_assistant_auth_session",
  NEXT_PUBLIC_AUTH_MODE_COOKIE: process.env.NEXT_PUBLIC_AUTH_MODE_COOKIE || "ma_auth_mode",
  NEXT_PUBLIC_AUTH_CALLBACK_PATH: process.env.NEXT_PUBLIC_AUTH_CALLBACK_PATH || "/auth/callback",
  NEXT_PUBLIC_LOGIN_PATH: process.env.NEXT_PUBLIC_LOGIN_PATH || "/login",
  NEXT_PUBLIC_WORKSPACE_PATH: process.env.NEXT_PUBLIC_WORKSPACE_PATH || "/app",
  NEXT_PUBLIC_RESET_PATH: process.env.NEXT_PUBLIC_RESET_PATH || "/auth/reset",
  NEXT_PUBLIC_PRIVACY_PATH: process.env.NEXT_PUBLIC_PRIVACY_PATH || "/privacy",
  NEXT_PUBLIC_TERMS_PATH: process.env.NEXT_PUBLIC_TERMS_PATH || "/terms",
  NEXT_PUBLIC_REQUEST_TIMEOUT_MS: process.env.NEXT_PUBLIC_REQUEST_TIMEOUT_MS || "15000",
  NEXT_PUBLIC_STREAM_TIMEOUT_MS: process.env.NEXT_PUBLIC_STREAM_TIMEOUT_MS || "120000",
  NEXT_PUBLIC_META_REVALIDATE_SECONDS: process.env.NEXT_PUBLIC_META_REVALIDATE_SECONDS || "60",
  NEXT_PUBLIC_METRICS_DEFAULT_WINDOW_DAYS: process.env.NEXT_PUBLIC_METRICS_DEFAULT_WINDOW_DAYS || "7",
  NEXT_PUBLIC_LOGS_POLL_LIMIT: process.env.NEXT_PUBLIC_LOGS_POLL_LIMIT || "25",
  NEXT_PUBLIC_DEMO_PROMPTS_JSON:
    process.env.NEXT_PUBLIC_DEMO_PROMPTS_JSON ||
    JSON.stringify([
      "Compare enterprise API gateway patterns",
      "Draft a follow-up email about release review",
    ]),
});

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
    refresh: vi.fn(),
  }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/",
}));
