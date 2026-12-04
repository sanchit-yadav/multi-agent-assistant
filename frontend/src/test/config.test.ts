import { describe, expect, it } from "vitest";
import { FrontendConfigError, parseFrontendConfig, type RawFrontendEnv } from "@/lib/config";

function validEnv(): RawFrontendEnv {
  return {
    NEXT_PUBLIC_API_URL: "http://localhost:8000",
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
    NEXT_PUBLIC_DEMO_PROMPTS_JSON: '["Prompt A"]',
  };
}

describe("frontend Rule-0 configuration", () => {
  it("parses valid environment configuration and trims trailing slashes", () => {
    const cfg = parseFrontendConfig({
      ...validEnv(),
      NEXT_PUBLIC_API_URL: "https://api.example.com/",
      NEXT_PUBLIC_SUPABASE_URL: "https://proj.supabase.co/",
      NEXT_PUBLIC_SUPABASE_ANON_KEY: "anon-public-key",
    });
    expect(cfg.apiUrl).toBe("https://api.example.com");
    expect(cfg.supabaseEnabled).toBe(true);
    expect(cfg.timeouts.requestMs).toBe(15000);
    expect(cfg.demoPrompts).toEqual(["Prompt A"]);
  });

  it("fails fast naming missing NEXT_PUBLIC_API_URL", () => {
    const env = validEnv();
    env.NEXT_PUBLIC_API_URL = "";
    expect(() => parseFrontendConfig(env)).toThrow(FrontendConfigError);
    expect(() => parseFrontendConfig(env)).toThrow(/NEXT_PUBLIC_API_URL/);
  });

  it("fails fast when Supabase URL is set without anon key", () => {
    const env = validEnv();
    env.NEXT_PUBLIC_SUPABASE_URL = "https://proj.supabase.co";
    env.NEXT_PUBLIC_SUPABASE_ANON_KEY = "";
    expect(() => parseFrontendConfig(env)).toThrow(/NEXT_PUBLIC_SUPABASE_ANON_KEY/);
  });

  it("fails fast on malformed NEXT_PUBLIC_DEMO_PROMPTS_JSON", () => {
    const env = validEnv();
    env.NEXT_PUBLIC_DEMO_PROMPTS_JSON = "{not-an-array}";
    expect(() => parseFrontendConfig(env)).toThrow(/NEXT_PUBLIC_DEMO_PROMPTS_JSON/);
  });
});
