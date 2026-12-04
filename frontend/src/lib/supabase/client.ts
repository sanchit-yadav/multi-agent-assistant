import { createBrowserClient } from "@supabase/ssr";
import type { SupabaseClient } from "@supabase/supabase-js";
import { getFrontendConfig } from "@/lib/config";

let browserClient: SupabaseClient | null = null;

export function getSupabaseBrowserClient(): SupabaseClient | null {
  const cfg = getFrontendConfig();
  if (!cfg.supabaseEnabled) {
    return null;
  }
  if (!browserClient) {
    browserClient = createBrowserClient(cfg.supabaseUrl, cfg.supabaseAnonKey);
  }
  return browserClient;
}
