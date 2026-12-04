import { NextResponse } from "next/server";
import { getFrontendConfig } from "@/lib/config";
import { getSupabaseServerClient } from "@/lib/supabase/server";

export async function GET(request: Request) {
  const cfg = getFrontendConfig();
  const requestUrl = new URL(request.url);
  const code = requestUrl.searchParams.get("code");
  const nextParam = requestUrl.searchParams.get("next");
  const safeNext =
    nextParam && nextParam.startsWith("/") && !nextParam.startsWith("//")
      ? nextParam
      : cfg.routes.workspace;

  if (code) {
    const supabase = await getSupabaseServerClient();
    if (supabase) {
      const { error } = await supabase.auth.exchangeCodeForSession(code);
      if (!error) {
        return NextResponse.redirect(new URL(safeNext, requestUrl.origin));
      }
    }
  }

  const errorRedirect = new URL(cfg.routes.login, requestUrl.origin);
  errorRedirect.searchParams.set("error", "auth_callback_failed");
  return NextResponse.redirect(errorRedirect);
}
