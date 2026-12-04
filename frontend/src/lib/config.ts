import { z } from "zod";

export class FrontendConfigError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "FrontendConfigError";
  }
}

export interface RawFrontendEnv {
  NEXT_PUBLIC_API_URL?: string;
  NEXT_PUBLIC_SUPABASE_URL?: string;
  NEXT_PUBLIC_SUPABASE_ANON_KEY?: string;
  NEXT_PUBLIC_REQUIRE_SUPABASE_AUTH?: string;
  NEXT_PUBLIC_AUTH_STORAGE_KEY?: string;
  NEXT_PUBLIC_AUTH_MODE_COOKIE?: string;
  NEXT_PUBLIC_AUTH_CALLBACK_PATH?: string;
  NEXT_PUBLIC_LOGIN_PATH?: string;
  NEXT_PUBLIC_WORKSPACE_PATH?: string;
  NEXT_PUBLIC_RESET_PATH?: string;
  NEXT_PUBLIC_PRIVACY_PATH?: string;
  NEXT_PUBLIC_TERMS_PATH?: string;
  NEXT_PUBLIC_REQUEST_TIMEOUT_MS?: string;
  NEXT_PUBLIC_STREAM_TIMEOUT_MS?: string;
  NEXT_PUBLIC_META_REVALIDATE_SECONDS?: string;
  NEXT_PUBLIC_METRICS_DEFAULT_WINDOW_DAYS?: string;
  NEXT_PUBLIC_LOGS_POLL_LIMIT?: string;
  NEXT_PUBLIC_DEMO_PROMPTS_JSON?: string;
}

const VARIABLE_HELP: Record<string, { why: string; where: string }> = {
  NEXT_PUBLIC_API_URL: {
    why: "Needed so Next.js SSR and browser clients can reach the FastAPI backend.",
    where: "Copy from frontend/.env.example and set to your FastAPI origin (e.g. http://localhost:8000).",
  },
  NEXT_PUBLIC_SUPABASE_URL: {
    why: "Needed to initialize Supabase Auth client/SSR session handling.",
    where: "Copy your Project URL from Supabase Dashboard -> Project Settings -> Data API (see docs/SETUP_SUPABASE.md).",
  },
  NEXT_PUBLIC_SUPABASE_ANON_KEY: {
    why: "Needed for public client-side authentication with Supabase Auth.",
    where: "Copy your public anon/publishable key from Supabase Dashboard -> Project Settings -> API Keys.",
  },
  NEXT_PUBLIC_AUTH_STORAGE_KEY: {
    why: "Identifies browser storage key for guest/dev session credentials without hardcoded names.",
    where: "Copy default from frontend/.env.example into frontend/.env.local.",
  },
  NEXT_PUBLIC_AUTH_MODE_COOKIE: {
    why: "Cookie name read by Next.js proxy to preserve guest/dev auth continuity across navigation.",
    where: "Copy default from frontend/.env.example into frontend/.env.local.",
  },
  NEXT_PUBLIC_AUTH_CALLBACK_PATH: {
    why: "Route path for Supabase PKCE auth code exchange.",
    where: "Copy default (/auth/callback) from frontend/.env.example.",
  },
  NEXT_PUBLIC_LOGIN_PATH: {
    why: "Route path for sign-in, sign-up, and demo launch.",
    where: "Copy default (/login) from frontend/.env.example.",
  },
  NEXT_PUBLIC_WORKSPACE_PATH: {
    why: "Route path for the protected AI workspace.",
    where: "Copy default (/app) from frontend/.env.example.",
  },
  NEXT_PUBLIC_RESET_PATH: {
    why: "Route path for password recovery updates.",
    where: "Copy default (/auth/reset) from frontend/.env.example.",
  },
  NEXT_PUBLIC_PRIVACY_PATH: {
    why: "Route path for the Privacy Policy view.",
    where: "Copy default (/privacy) from frontend/.env.example.",
  },
  NEXT_PUBLIC_TERMS_PATH: {
    why: "Route path for the Terms of Service view.",
    where: "Copy default (/terms) from frontend/.env.example.",
  },
  NEXT_PUBLIC_REQUEST_TIMEOUT_MS: {
    why: "HTTP timeout for standard API requests in milliseconds.",
    where: "Copy default from frontend/.env.example.",
  },
  NEXT_PUBLIC_STREAM_TIMEOUT_MS: {
    why: "Streaming SSE timeout in milliseconds.",
    where: "Copy default from frontend/.env.example.",
  },
  NEXT_PUBLIC_META_REVALIDATE_SECONDS: {
    why: "Next.js fetch revalidation interval for GET /meta.",
    where: "Copy default from frontend/.env.example.",
  },
  NEXT_PUBLIC_METRICS_DEFAULT_WINDOW_DAYS: {
    why: "Default lookback window queried from GET /metrics/summary.",
    where: "Copy default from frontend/.env.example.",
  },
  NEXT_PUBLIC_LOGS_POLL_LIMIT: {
    why: "Page size requested for /logs/actions and /logs/errors.",
    where: "Copy default from frontend/.env.example.",
  },
  NEXT_PUBLIC_DEMO_PROMPTS_JSON: {
    why: "Starter conversation prompts supplied externally without hardcoded copy in UI components.",
    where: "Copy default JSON array from frontend/.env.example.",
  },
};

function isHttpUrl(value: string): boolean {
  try {
    const parsed = new URL(value);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

const httpUrlSchema = z
  .string()
  .trim()
  .min(1, "Must not be empty.")
  .refine(isHttpUrl, "Must be a valid http:// or https:// URL.");

const routePathSchema = z
  .string()
  .trim()
  .min(2, "Must be a route path.")
  .refine((v) => v.startsWith("/"), "Route path must start with '/'.");

const positiveIntSchema = z.coerce.number().int().positive("Must be a positive integer.");
const nonNegativeIntSchema = z.coerce.number().int().min(0, "Must be >= 0.");

const rawConfigSchema = z
  .object({
    NEXT_PUBLIC_API_URL: httpUrlSchema,
    NEXT_PUBLIC_SUPABASE_URL: z.string().trim().optional().default(""),
    NEXT_PUBLIC_SUPABASE_ANON_KEY: z.string().trim().optional().default(""),
    NEXT_PUBLIC_REQUIRE_SUPABASE_AUTH: z
      .string()
      .trim()
      .optional()
      .default("false")
      .transform((v) => v.toLowerCase() === "true"),
    NEXT_PUBLIC_AUTH_STORAGE_KEY: z.string().trim().min(1),
    NEXT_PUBLIC_AUTH_MODE_COOKIE: z.string().trim().min(1),
    NEXT_PUBLIC_AUTH_CALLBACK_PATH: routePathSchema,
    NEXT_PUBLIC_LOGIN_PATH: routePathSchema,
    NEXT_PUBLIC_WORKSPACE_PATH: routePathSchema,
    NEXT_PUBLIC_RESET_PATH: routePathSchema,
    NEXT_PUBLIC_PRIVACY_PATH: routePathSchema,
    NEXT_PUBLIC_TERMS_PATH: routePathSchema,
    NEXT_PUBLIC_REQUEST_TIMEOUT_MS: positiveIntSchema,
    NEXT_PUBLIC_STREAM_TIMEOUT_MS: positiveIntSchema,
    NEXT_PUBLIC_META_REVALIDATE_SECONDS: nonNegativeIntSchema,
    NEXT_PUBLIC_METRICS_DEFAULT_WINDOW_DAYS: positiveIntSchema,
    NEXT_PUBLIC_LOGS_POLL_LIMIT: positiveIntSchema,
    NEXT_PUBLIC_DEMO_PROMPTS_JSON: z.string().trim().min(2),
  })
  .superRefine((val, ctx) => {
    const hasUrl = val.NEXT_PUBLIC_SUPABASE_URL.length > 0;
    const hasKey = val.NEXT_PUBLIC_SUPABASE_ANON_KEY.length > 0;

    if (val.NEXT_PUBLIC_REQUIRE_SUPABASE_AUTH && (!hasUrl || !hasKey)) {
      if (!hasUrl) {
        ctx.addIssue({
          code: "custom",
          path: ["NEXT_PUBLIC_SUPABASE_URL"],
          message: "Required when NEXT_PUBLIC_REQUIRE_SUPABASE_AUTH=true.",
        });
      }
      if (!hasKey) {
        ctx.addIssue({
          code: "custom",
          path: ["NEXT_PUBLIC_SUPABASE_ANON_KEY"],
          message: "Required when NEXT_PUBLIC_REQUIRE_SUPABASE_AUTH=true.",
        });
      }
    }

    if (hasUrl && !isHttpUrl(val.NEXT_PUBLIC_SUPABASE_URL)) {
      ctx.addIssue({
        code: "custom",
        path: ["NEXT_PUBLIC_SUPABASE_URL"],
        message: "Must be a valid https:// or http:// Supabase project URL.",
      });
    }

    if (hasUrl && !hasKey) {
      ctx.addIssue({
        code: "custom",
        path: ["NEXT_PUBLIC_SUPABASE_ANON_KEY"],
        message: "Must be set alongside NEXT_PUBLIC_SUPABASE_URL.",
      });
    }

    if (hasKey && !hasUrl) {
      ctx.addIssue({
        code: "custom",
        path: ["NEXT_PUBLIC_SUPABASE_URL"],
        message: "Must be set alongside NEXT_PUBLIC_SUPABASE_ANON_KEY.",
      });
    }

    try {
      const parsedPrompts = JSON.parse(val.NEXT_PUBLIC_DEMO_PROMPTS_JSON);
      if (!Array.isArray(parsedPrompts) || parsedPrompts.some((p) => typeof p !== "string")) {
        ctx.addIssue({
          code: "custom",
          path: ["NEXT_PUBLIC_DEMO_PROMPTS_JSON"],
          message: "Must be a JSON array of prompt strings.",
        });
      }
    } catch {
      ctx.addIssue({
        code: "custom",
        path: ["NEXT_PUBLIC_DEMO_PROMPTS_JSON"],
        message: "Must be valid JSON.",
      });
    }
  });

export interface FrontendConfig {
  apiUrl: string;
  supabaseUrl: string;
  supabaseAnonKey: string;
  supabaseEnabled: boolean;
  requireSupabaseAuth: boolean;
  authStorageKey: string;
  authModeCookie: string;
  routes: {
    authCallback: string;
    login: string;
    workspace: string;
    reset: string;
    privacy: string;
    terms: string;
  };
  timeouts: {
    requestMs: number;
    streamMs: number;
  };
  metaRevalidateSeconds: number;
  metricsDefaultWindowDays: number;
  logsPollLimit: number;
  demoPrompts: string[];
}

export function parseFrontendConfig(rawEnv: RawFrontendEnv): FrontendConfig {
  const result = rawConfigSchema.safeParse(rawEnv);
  if (!result.success) {
    const details = result.error.issues
      .map((issue) => {
        const key = String(issue.path[0] ?? "FRONTEND_CONFIG");
        const help = VARIABLE_HELP[key];
        const hint = help ? ` (${help.why} ${help.where})` : "";
        return `- ${key}: ${issue.message}${hint}`;
      })
      .join("\n");
    throw new FrontendConfigError(`Invalid or missing frontend environment configuration:\n${details}`);
  }

  const d = result.data;
  const demoPrompts = JSON.parse(d.NEXT_PUBLIC_DEMO_PROMPTS_JSON) as string[];

  return {
    apiUrl: d.NEXT_PUBLIC_API_URL.replace(/\/+$/, ""),
    supabaseUrl: d.NEXT_PUBLIC_SUPABASE_URL.replace(/\/+$/, ""),
    supabaseAnonKey: d.NEXT_PUBLIC_SUPABASE_ANON_KEY,
    supabaseEnabled: d.NEXT_PUBLIC_SUPABASE_URL.length > 0 && d.NEXT_PUBLIC_SUPABASE_ANON_KEY.length > 0,
    requireSupabaseAuth: d.NEXT_PUBLIC_REQUIRE_SUPABASE_AUTH,
    authStorageKey: d.NEXT_PUBLIC_AUTH_STORAGE_KEY,
    authModeCookie: d.NEXT_PUBLIC_AUTH_MODE_COOKIE,
    routes: {
      authCallback: d.NEXT_PUBLIC_AUTH_CALLBACK_PATH,
      login: d.NEXT_PUBLIC_LOGIN_PATH,
      workspace: d.NEXT_PUBLIC_WORKSPACE_PATH,
      reset: d.NEXT_PUBLIC_RESET_PATH,
      privacy: d.NEXT_PUBLIC_PRIVACY_PATH,
      terms: d.NEXT_PUBLIC_TERMS_PATH,
    },
    timeouts: {
      requestMs: d.NEXT_PUBLIC_REQUEST_TIMEOUT_MS,
      streamMs: d.NEXT_PUBLIC_STREAM_TIMEOUT_MS,
    },
    metaRevalidateSeconds: d.NEXT_PUBLIC_META_REVALIDATE_SECONDS,
    metricsDefaultWindowDays: d.NEXT_PUBLIC_METRICS_DEFAULT_WINDOW_DAYS,
    logsPollLimit: d.NEXT_PUBLIC_LOGS_POLL_LIMIT,
    demoPrompts,
  };
}

let cachedConfig: FrontendConfig | null = null;

/**
 * Static property accesses are required by Next.js to inline NEXT_PUBLIC_* env vars
 * into browser bundles at build time.
 */
export function getFrontendConfig(): FrontendConfig {
  if (cachedConfig) return cachedConfig;
  cachedConfig = parseFrontendConfig({
    NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL,
    NEXT_PUBLIC_SUPABASE_URL: process.env.NEXT_PUBLIC_SUPABASE_URL,
    NEXT_PUBLIC_SUPABASE_ANON_KEY: process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY,
    NEXT_PUBLIC_REQUIRE_SUPABASE_AUTH: process.env.NEXT_PUBLIC_REQUIRE_SUPABASE_AUTH,
    NEXT_PUBLIC_AUTH_STORAGE_KEY: process.env.NEXT_PUBLIC_AUTH_STORAGE_KEY,
    NEXT_PUBLIC_AUTH_MODE_COOKIE: process.env.NEXT_PUBLIC_AUTH_MODE_COOKIE,
    NEXT_PUBLIC_AUTH_CALLBACK_PATH: process.env.NEXT_PUBLIC_AUTH_CALLBACK_PATH,
    NEXT_PUBLIC_LOGIN_PATH: process.env.NEXT_PUBLIC_LOGIN_PATH,
    NEXT_PUBLIC_WORKSPACE_PATH: process.env.NEXT_PUBLIC_WORKSPACE_PATH,
    NEXT_PUBLIC_RESET_PATH: process.env.NEXT_PUBLIC_RESET_PATH,
    NEXT_PUBLIC_PRIVACY_PATH: process.env.NEXT_PUBLIC_PRIVACY_PATH,
    NEXT_PUBLIC_TERMS_PATH: process.env.NEXT_PUBLIC_TERMS_PATH,
    NEXT_PUBLIC_REQUEST_TIMEOUT_MS: process.env.NEXT_PUBLIC_REQUEST_TIMEOUT_MS,
    NEXT_PUBLIC_STREAM_TIMEOUT_MS: process.env.NEXT_PUBLIC_STREAM_TIMEOUT_MS,
    NEXT_PUBLIC_META_REVALIDATE_SECONDS: process.env.NEXT_PUBLIC_META_REVALIDATE_SECONDS,
    NEXT_PUBLIC_METRICS_DEFAULT_WINDOW_DAYS: process.env.NEXT_PUBLIC_METRICS_DEFAULT_WINDOW_DAYS,
    NEXT_PUBLIC_LOGS_POLL_LIMIT: process.env.NEXT_PUBLIC_LOGS_POLL_LIMIT,
    NEXT_PUBLIC_DEMO_PROMPTS_JSON: process.env.NEXT_PUBLIC_DEMO_PROMPTS_JSON,
  });
  return cachedConfig;
}

export function resetFrontendConfigCache(): void {
  cachedConfig = null;
}

export function getServerApiUrl(): string {
  const cfg = getFrontendConfig();
  if (typeof window !== "undefined") {
    return cfg.apiUrl;
  }
  const internal = (process.env.API_INTERNAL_URL || "").trim();
  if (!internal) return cfg.apiUrl;
  if (!isHttpUrl(internal)) {
    throw new FrontendConfigError(
      "API_INTERNAL_URL must be a valid http:// or https:// URL when configured for server-side rendering."
    );
  }
  return internal.replace(/\/+$/, "");
}
