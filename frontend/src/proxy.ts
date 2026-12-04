import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";
import { getFrontendConfig } from "@/lib/config";

export async function proxy(request: NextRequest) {
  const cfg = getFrontendConfig();
  let response = NextResponse.next({ request });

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
    return NextResponse.redirect(redirectUrl);
  }

  return response;
}

export const config = {
  matcher: [
    "/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp)$).*)",
  ],
};
