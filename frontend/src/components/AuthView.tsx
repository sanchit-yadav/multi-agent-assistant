"use client";

import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import {
  AlertCircle,
  CheckCircle2,
  KeyRound,
  LogIn,
  Mail,
  Play,
  Shield,
  UserPlus,
} from "lucide-react";
import { ApiClientError, getAuthMe, getClientMeta, startGuestDemo } from "@/lib/api";
import { getFrontendConfig } from "@/lib/config";
import { setLocalAuth } from "@/lib/session-store";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import type { MetaResponse } from "@/lib/types";
import { MetaShell } from "@/components/MetaShell";

interface AuthViewProps {
  initialMeta: MetaResponse | null;
}

type AuthTab = "signin" | "signup" | "forgot";

export function AuthView({ initialMeta }: AuthViewProps) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const cfg = getFrontendConfig();

  const [meta, setMeta] = useState<MetaResponse | null>(initialMeta);
  const [tab, setTab] = useState<AuthTab>("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [devToken, setDevToken] = useState("");
  const [showDevToken, setShowDevToken] = useState(false);

  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(
    searchParams.get("error") ? "Authentication could not be completed. Please try again." : null
  );
  const [infoMsg, setInfoMsg] = useState<string | null>(null);

  useEffect(() => {
    if (meta) return;
    getClientMeta()
      .then(setMeta)
      .catch(() => {
        // Handled cleanly in UI state
      });
  }, [meta]);

  const supabase = getSupabaseBrowserClient();
  const nextTarget = searchParams.get("next");
  const destination =
    nextTarget && nextTarget.startsWith("/") && !nextTarget.startsWith("//")
      ? nextTarget
      : cfg.routes.workspace;

  async function handleSupabaseSubmit(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setInfoMsg(null);

    if (!supabase) {
      setErrorMsg(
        "Supabase Auth is not configured on this environment (NEXT_PUBLIC_SUPABASE_URL / NEXT_PUBLIC_SUPABASE_ANON_KEY). Use Guest Demo or Developer Token."
      );
      return;
    }

    setBusy(true);
    try {
      if (tab === "signin") {
        const { error } = await supabase.auth.signInWithPassword({ email, password });
        if (error) throw error;
        router.push(destination);
        router.refresh();
      } else if (tab === "signup") {
        const emailRedirectTo = `${window.location.origin}${cfg.routes.authCallback}?next=${encodeURIComponent(destination)}`;
        const { data, error } = await supabase.auth.signUp({
          email,
          password,
          options: { emailRedirectTo },
        });
        if (error) throw error;
        if (data.session) {
          router.push(destination);
          router.refresh();
        } else {
          setInfoMsg(
            "Account created. Please check your inbox and confirm your email address before signing in."
          );
          setTab("signin");
        }
      } else {
        const redirectTo = `${window.location.origin}${cfg.routes.authCallback}?next=${encodeURIComponent(cfg.routes.reset)}`;
        const { error } = await supabase.auth.resetPasswordForEmail(email, { redirectTo });
        if (error) throw error;
        setInfoMsg("Password reset instructions have been sent to your email address.");
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleGoogleLogin() {
    if (!supabase) return;
    setErrorMsg(null);
    setBusy(true);
    try {
      const redirectTo = `${window.location.origin}${cfg.routes.authCallback}?next=${encodeURIComponent(destination)}`;
      const { error } = await supabase.auth.signInWithOAuth({
        provider: "google",
        options: { redirectTo },
      });
      if (error) throw error;
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Google sign-in failed.");
      setBusy(false);
    }
  }

  async function handleGuestDemo() {
    setErrorMsg(null);
    setInfoMsg(null);
    setBusy(true);
    try {
      const demo = await startGuestDemo();
      setLocalAuth({ token: demo.token, userId: demo.user_id, mode: "demo" });
      router.push(destination);
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.detail : "Unable to start guest demo.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDevTokenSubmit(e: React.FormEvent) {
    e.preventDefault();
    const cleaned = devToken.trim();
    if (!cleaned) return;
    setErrorMsg(null);
    setBusy(true);
    try {
      const me = await getAuthMe(cleaned);
      setLocalAuth({ token: cleaned, userId: me.user_id, mode: "token" });
      router.push(destination);
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.detail : "Invalid bearer token.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <MetaShell meta={meta}>
      <div className="mx-auto flex max-w-md flex-col justify-center px-4 py-12 sm:py-16">
        <div className="surface-card rounded-2xl p-6 sm:p-8 space-y-6">
          <div className="space-y-1.5 text-center">
            <h1 className="text-xl font-bold text-slate-50">
              {meta ? `Sign in to ${meta.app_name}` : "Workspace Access"}
            </h1>
            <p className="text-xs text-slate-400">
              Your conversations, pending approvals, and vector memory stay strictly isolated to your account.
            </p>
          </div>

          {errorMsg && (
            <div className="flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
              <AlertCircle className="h-4 w-4 shrink-0 text-rose-400 mt-0.5" />
              <span>{errorMsg}</span>
            </div>
          )}

          {infoMsg && (
            <div className="flex items-start gap-2.5 rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-3 text-xs text-emerald-200">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400 mt-0.5" />
              <span>{infoMsg}</span>
            </div>
          )}

          {meta?.features.guest_demo_enabled && !meta.features.maintenance_read_only && (
            <button
              type="button"
              onClick={handleGuestDemo}
              disabled={busy}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-cyan-400 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-cyan-300 disabled:opacity-60 cursor-pointer"
            >
              <Play className="h-4 w-4 fill-current" />
              Launch Instant Guest Demo
            </button>
          )}

          <div className="relative flex items-center py-1">
            <div className="grow border-t border-slate-800" />
            <span className="mx-3 shrink text-[11px] font-mono uppercase text-slate-500">
              Account Sign-In
            </span>
            <div className="grow border-t border-slate-800" />
          </div>

          <div className="grid grid-cols-3 gap-1.5 rounded-xl border border-slate-800 bg-slate-950/70 p-1 text-xs">
            <button
              type="button"
              onClick={() => setTab("signin")}
              className={`rounded-lg py-1.5 font-medium transition cursor-pointer ${
                tab === "signin" ? "bg-slate-800 text-slate-100" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => setTab("signup")}
              className={`rounded-lg py-1.5 font-medium transition cursor-pointer ${
                tab === "signup" ? "bg-slate-800 text-slate-100" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Sign Up
            </button>
            <button
              type="button"
              onClick={() => setTab("forgot")}
              className={`rounded-lg py-1.5 font-medium transition cursor-pointer ${
                tab === "forgot" ? "bg-slate-800 text-slate-100" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Reset
            </button>
          </div>

          <form onSubmit={handleSupabaseSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <label className="block text-xs font-medium text-slate-300" htmlFor="auth-email">
                Email Address
              </label>
              <div className="relative">
                <Mail className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                <input
                  id="auth-email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  className="w-full rounded-xl border border-slate-700/80 bg-slate-950/70 py-2 pl-9 pr-3 text-sm text-slate-100 placeholder:text-slate-500 focus:border-cyan-400 focus:outline-none"
                />
              </div>
            </div>

            {tab !== "forgot" && (
              <div className="space-y-1.5">
                <label className="block text-xs font-medium text-slate-300" htmlFor="auth-password">
                  Password
                </label>
                <input
                  id="auth-password"
                  type="password"
                  required
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full rounded-xl border border-slate-700/80 bg-slate-950/70 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:border-cyan-400 focus:outline-none"
                />
              </div>
            )}

            <button
              type="submit"
              disabled={busy || !cfg.supabaseEnabled}
              className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-700 bg-slate-800/90 px-4 py-2.5 text-sm font-semibold text-slate-100 transition hover:bg-slate-700 disabled:opacity-50 cursor-pointer"
            >
              {tab === "signin" && (
                <>
                  <LogIn className="h-4 w-4" />
                  Sign In with Email
                </>
              )}
              {tab === "signup" && (
                <>
                  <UserPlus className="h-4 w-4" />
                  Create Account
                </>
              )}
              {tab === "forgot" && <>Send Password Reset Link</>}
            </button>

            {!cfg.supabaseEnabled && (
              <p className="text-[11px] text-amber-300/90 text-center">
                Supabase client env vars are empty. Configure <code className="font-mono">NEXT_PUBLIC_SUPABASE_URL</code> &{" "}
                <code className="font-mono">NEXT_PUBLIC_SUPABASE_ANON_KEY</code> to enable email sign-in.
              </p>
            )}
          </form>

          {cfg.supabaseEnabled && (
            <button
              type="button"
              onClick={handleGoogleLogin}
              disabled={busy}
              className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-700/80 bg-slate-950/60 px-4 py-2 text-xs font-medium text-slate-200 transition hover:border-slate-500 cursor-pointer"
            >
              Continue with Google (Login Only)
            </button>
          )}

          {/* Optional Developer Token Section */}
          <div className="border-t border-slate-800/80 pt-4">
            <button
              type="button"
              onClick={() => setShowDevToken((prev) => !prev)}
              className="flex w-full items-center justify-between text-xs text-slate-400 hover:text-slate-200 cursor-pointer"
            >
              <span className="inline-flex items-center gap-1.5">
                <KeyRound className="h-3.5 w-3.5" />
                Developer Service Token (Optional)
              </span>
              <span>{showDevToken ? "Hide" : "Expand"}</span>
            </button>

            {showDevToken && (
              <form onSubmit={handleDevTokenSubmit} className="mt-3 flex gap-2">
                <input
                  type="password"
                  value={devToken}
                  onChange={(e) => setDevToken(e.target.value)}
                  placeholder="Bearer token from USER_TOKENS"
                  className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100 focus:border-cyan-400 focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={busy}
                  className="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 hover:bg-slate-700 cursor-pointer"
                >
                  Verify
                </button>
              </form>
            )}
          </div>

          <div className="flex items-center justify-center gap-2 text-[11px] text-slate-500">
            <Shield className="h-3.5 w-3.5" />
            <span>
              Protected under{" "}
              <Link href={cfg.routes.privacy} className="underline hover:text-slate-300">
                Privacy
              </Link>{" "}
              &{" "}
              <Link href={cfg.routes.terms} className="underline hover:text-slate-300">
                Terms
              </Link>
            </span>
          </div>
        </div>
      </div>
    </MetaShell>
  );
}
