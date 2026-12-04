import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";
import { getFrontendConfig } from "@/lib/config";

function buildCspHeader(apiUrl: string, supabaseUrl: string, isDev: boolean): string {
  const connectOrigins = ["'self'", apiUrl, supabaseUrl].filter(Boolean).join(" ");
  const scriptSrc = isDev ? "'self' 'unsafe-inline' 'unsafe-eval'" : "'self' 'unsafe-inline'";
  return [
    "default-src 'self'",
    `script-src ${scriptSrc}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    `connect-src ${connectOrigins}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

export async function proxy(request: NextRequest) {
  const cfg = getFrontendConfig();
  const isDev = process.env.NODE_ENV !== "production";
  const csp = buildCspHeader(cfg.apiUrl, cfg.supabaseUrl, isDev);

  let response = NextResponse.next({ request });
  response.headers.set("Content-Security-Policy", csp);

  let hasSupabaseUser = false;

  if (cfg.supabaseEnabled) {
    const supabase = createServerClient(cfg.supabaseUrl, cfg.supabaseAnonKey, {
      cookies: {
        getAll() {
          return request.cookies.getAll();
        },
        setAll(cookiesToSet) {
          cookiesToSet.forEach(({ name, value }) => request.cookies.set(name, value));
          response = NextResponse.next({ request });
          response.headers.set("Content-Security-Policy", csp);
          cookiesToSet.forEach(({ name, value, options }) =>
            response.cookies.set(name, value, options)
          );
        },
      },
    });

    const {
      data: { user },
    } = await supabase.auth.getUser();
    hasSupabaseUser = Boolean(user);
  }

  const pathname = request.nextUrl.pathname;
  const authModeCookie = request.cookies.get(cfg.authModeCookie)?.value;
  const hasLocalSessionCookie = authModeCookie === "demo" || authModeCookie === "token";

  const isWorkspaceRoute =
    pathname === cfg.routes.workspace || pathname.startsWith(`${cfg.routes.workspace}/`);

  if (isWorkspaceRoute && !hasSupabaseUser && !hasLocalSessionCookie) {
    const redirectUrl = request.nextUrl.clone();
    redirectUrl.pathname = cfg.routes.login;
    redirectUrl.searchParams.set("next", pathname);
    const redirectResp = NextResponse.redirect(redirectUrl);
    redirectResp.headers.set("Content-Security-Policy", csp);
    return redirectResp;
  }

  return response;
}

export const config = {
  matcher: [
    "/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp)$).*)",
  ],
};
