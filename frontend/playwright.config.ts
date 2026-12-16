import { defineConfig, devices } from "@playwright/test";

const E2E_PORT = process.env.E2E_PORT || "3100";
const BASE_URL = `http://127.0.0.1:${E2E_PORT}`;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 2 : 0,
  workers: process.env.CI ? 1 : undefined,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: BASE_URL,
    trace: "on-first-retry",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: {
    command:
      process.env.PW_SKIP_BUILD === "1"
        ? "node scripts/start-e2e-server.mjs"
        : "npm run build && node scripts/start-e2e-server.mjs",
    url: BASE_URL,
    reuseExistingServer: !process.env.CI,
    timeout: 120 * 1000,
    env: {
      E2E_PORT,
      API_INTERNAL_URL: "http://127.0.0.1:59999",
      NEXT_PUBLIC_API_URL: "http://127.0.0.1:8000",
      NEXT_PUBLIC_SUPABASE_URL: "",
      NEXT_PUBLIC_SUPABASE_ANON_KEY: "",
      NEXT_PUBLIC_REQUIRE_SUPABASE_AUTH: "false",
      NEXT_PUBLIC_AUTH_STORAGE_KEY: "ma_assistant_auth_session",
      NEXT_PUBLIC_AUTH_MODE_COOKIE: "ma_auth_mode",
      NEXT_PUBLIC_AUTH_CALLBACK_PATH: "/auth/callback",
      NEXT_PUBLIC_LOGIN_PATH: "/login",
      NEXT_PUBLIC_WORKSPACE_PATH: "/app",
      NEXT_PUBLIC_RESET_PATH: "/auth/reset",
      NEXT_PUBLIC_PRIVACY_PATH: "/privacy",
      NEXT_PUBLIC_TERMS_PATH: "/terms",
      NEXT_PUBLIC_REQUEST_TIMEOUT_MS: "15000",
      NEXT_PUBLIC_STREAM_TIMEOUT_MS: "120000",
      NEXT_PUBLIC_META_REVALIDATE_SECONDS: "60",
      NEXT_PUBLIC_METRICS_DEFAULT_WINDOW_DAYS: "7",
      NEXT_PUBLIC_LOGS_POLL_LIMIT: "25",
      NEXT_PUBLIC_DEMO_PROMPTS_JSON: '["Compare enterprise AI gateway patterns"]',
    },
  },
});
