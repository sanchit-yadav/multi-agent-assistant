import { createServerClient } from "@supabase/ssr";
import type { SupabaseClient } from "@supabase/supabase-js";
import { cookies } from "next/headers";
import { getFrontendConfig } from "@/lib/config";

export async function getSupabaseServerClient(): Promise<SupabaseClient | null> {
  const cfg = getFrontendConfig();
  if (!cfg.supabaseEnabled) {
    return null;
  }
  const cookieStore = await cookies();
  return createServerClient(cfg.supabaseUrl, cfg.supabaseAnonKey, {
    cookies: {
      getAll() {
        return cookieStore.getAll();
      },
      setAll(cookiesToSet) {
        try {
          cookiesToSet.forEach(({ name, value, options }) => {
            cookieStore.set(name, value, options);
          });
        } catch {
          // Server Components cannot mutate response headers directly; proxy handles token refresh.
        }
      },
    },
  });
}
