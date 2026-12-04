"use client";

import { getFrontendConfig } from "@/lib/config";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

export type AuthMode = "supabase" | "demo" | "token";

export interface StoredLocalAuth {
  token: string;
  userId: string;
  mode: "demo" | "token";
}

function setAuthModeCookie(mode: "demo" | "token" | null): void {
  if (typeof document === "undefined") return;
  const cfg = getFrontendConfig();
  if (!mode) {
    document.cookie = `${cfg.authModeCookie}=; Path=/; Max-Age=0; SameSite=Lax`;
    return;
  }
  document.cookie = `${cfg.authModeCookie}=${encodeURIComponent(mode)}; Path=/; SameSite=Lax`;
}

export function getLocalAuth(): StoredLocalAuth | null {
  if (typeof window === "undefined") return null;
  const cfg = getFrontendConfig();
  const raw = window.sessionStorage.getItem(cfg.authStorageKey);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as Partial<StoredLocalAuth>;
    if (
      typeof parsed.token === "string" &&
      parsed.token.length > 0 &&
      typeof parsed.userId === "string" &&
      (parsed.mode === "demo" || parsed.mode === "token")
    ) {
      return { token: parsed.token, userId: parsed.userId, mode: parsed.mode };
    }
  } catch {
    return null;
  }
  return null;
}

export function setLocalAuth(auth: StoredLocalAuth): void {
  if (typeof window === "undefined") return;
  const cfg = getFrontendConfig();
  window.sessionStorage.setItem(cfg.authStorageKey, JSON.stringify(auth));
  setAuthModeCookie(auth.mode);
}

export function clearLocalAuth(): void {
  if (typeof window === "undefined") return;
  const cfg = getFrontendConfig();
  window.sessionStorage.removeItem(cfg.authStorageKey);
  setAuthModeCookie(null);
}

export async function resolveActiveBearerToken(): Promise<{ token: string; mode: AuthMode } | null> {
  const supabase = getSupabaseBrowserClient();
  if (supabase) {
    const {
      data: { session },
    } = await supabase.auth.getSession();
    if (session?.access_token) {
      return { token: session.access_token, mode: "supabase" };
    }
  }
  const local = getLocalAuth();
  if (local) {
    return { token: local.token, mode: local.mode };
  }
  return null;
}

export async function signOutAllSessions(): Promise<void> {
  clearLocalAuth();
  const supabase = getSupabaseBrowserClient();
  if (supabase) {
    await supabase.auth.signOut();
  }
}
