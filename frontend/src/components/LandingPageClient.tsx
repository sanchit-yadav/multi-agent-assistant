"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Cpu,
  Database,
  Gauge,
  Lock,
  Play,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { ApiClientError, getClientHealth, getClientMeta, startGuestDemo } from "@/lib/api";
import { getFrontendConfig } from "@/lib/config";
import { setLocalAuth } from "@/lib/session-store";
import type { HealthResponse, MetaResponse } from "@/lib/types";
import { MetaShell } from "@/components/MetaShell";

interface LandingPageClientProps {
  initialMeta: MetaResponse | null;
  initialHealth: HealthResponse | null;
  initialError: string | null;
}

export function LandingPageClient({
  initialMeta,
  initialHealth,
  initialError,
}: LandingPageClientProps) {
  const router = useRouter();
  const cfg = getFrontendConfig();

  const [meta, setMeta] = useState<MetaResponse | null>(initialMeta);
  const [health, setHealth] = useState<HealthResponse | null>(initialHealth);
  const [loadError, setLoadError] = useState<string | null>(initialError);
  const [retrying, setRetrying] = useState(false);
  const [launchingDemo, setLaunchingDemo] = useState(false);
  const [demoError, setDemoError] = useState<string | null>(null);

  async function refreshMetaAndHealth(): Promise<void> {
    setRetrying(true);
    try {
      const [m, h] = await Promise.all([getClientMeta(), getClientHealth().catch(() => null)]);
      setMeta(m);
      setHealth(h);
      setLoadError(null);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to reach /meta endpoint.");
    } finally {
      setRetrying(false);
    }
  }

  useEffect(() => {
    if (meta) return;
    let active = true;
    void Promise.all([getClientMeta(), getClientHealth().catch(() => null)])
      .then(([m, h]) => {
        if (!active) return;
        setMeta(m);
        setHealth(h);
        setLoadError(null);
      })
      .catch((err) => {
        if (!active) return;
        setLoadError(err instanceof Error ? err.message : "Failed to reach /meta endpoint.");
      });
    return () => {
      active = false;
    };
  }, [meta]);

  async function handleLaunchDemo() {
    setDemoError(null);
    setLaunchingDemo(true);
    try {
      const demo = await startGuestDemo();
      setLocalAuth({ token: demo.token, userId: demo.user_id, mode: "demo" });
      router.push(cfg.routes.workspace);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setDemoError(err.detail);
      } else {
        setDemoError(err instanceof Error ? err.message : "Unable to launch guest demo.");
      }
    } finally {
      setLaunchingDemo(false);
    }
  }

  return (
    <MetaShell meta={meta}>
      {/* Hero Section */}
      <section className="mx-auto max-w-7xl px-4 pt-12 pb-16 sm:px-6 lg:px-8 lg:pt-20">
        {loadError && !meta && (
          <div className="mb-8 flex flex-wrap items-start justify-between gap-3 rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm text-amber-200">
            <div className="flex items-start gap-3">
              <AlertTriangle className="h-5 w-5 shrink-0 text-amber-400" />
              <div>
                <p className="font-semibold">Backend metadata unavailable</p>
                <p className="text-xs text-amber-200/80 mt-0.5">
                  {loadError} (Configured API URL: <code className="font-mono">{cfg.apiUrl}</code>). Hosted free-tier APIs may take up to ~50s to wake from idle sleep.
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => void refreshMetaAndHealth()}
              disabled={retrying}
              className="rounded-lg border border-amber-400/50 bg-amber-500/20 px-3 py-1.5 text-xs font-semibold text-amber-100 transition hover:bg-amber-500/30 disabled:opacity-60 cursor-pointer"
            >
              {retrying ? "Retrying..." : "Retry Connection"}
            </button>
          </div>
        )}

        <div className="grid gap-10 lg:grid-cols-12 lg:items-center">
          <div className="lg:col-span-7 space-y-6">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="inline-flex items-center gap-2 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 text-xs font-mono text-cyan-300">
                <Sparkles className="h-3.5 w-3.5" />
                {meta ? `${meta.agents.length} Active Agents` : "Loading /meta..."}
              </span>
              {health && (
                <span
                  className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-mono ${
                    health.status === "ok"
                      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                      : "border-amber-500/30 bg-amber-500/10 text-amber-300"
                  }`}
                >
                  <Activity className="h-3 w-3" />
                  system: {health.status}
                </span>
              )}
              {meta?.features.maintenance_read_only && (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-rose-500/40 bg-rose-500/10 px-3 py-1 text-xs font-mono text-rose-300">
                  Maintenance Read-Only
                </span>
              )}
            </div>

            <h1 className="text-3xl font-bold tracking-tight text-slate-50 sm:text-5xl lg:leading-[1.12]">
              {meta ? meta.app_tagline : "Loading assistant configuration..."}
            </h1>

            <p className="max-w-2xl text-base leading-relaxed text-slate-300 sm:text-lg">
              {meta
                ? meta.app_description
                : "Connect the FastAPI backend to load live agent configurations, limits, and active capabilities from /meta."}
            </p>

            {demoError && (
              <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
                {demoError}
              </div>
            )}

            <div className="flex flex-wrap items-center gap-3.5 pt-2">
              {meta?.features.guest_demo_enabled && !meta.features.maintenance_read_only && (
                <button
                  type="button"
                  onClick={handleLaunchDemo}
                  disabled={launchingDemo}
                  className="inline-flex items-center gap-2 rounded-xl bg-cyan-400 px-5 py-3 text-sm font-semibold text-slate-950 shadow-lg shadow-cyan-500/15 transition hover:bg-cyan-300 disabled:opacity-60 cursor-pointer"
                >
                  <Play className="h-4 w-4 fill-current" />
                  {launchingDemo ? "Starting Demo Session..." : "Try Interactive Demo"}
                </button>
              )}

              <Link
                href={cfg.routes.workspace}
                className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900/80 px-5 py-3 text-sm font-semibold text-slate-100 transition hover:border-cyan-400/50 hover:bg-slate-800"
              >
                Open Workspace
                <ArrowRight className="h-4 w-4" />
              </Link>

              <Link
                href={cfg.routes.login}
                className="inline-flex items-center gap-2 rounded-xl border border-slate-800 bg-transparent px-4 py-3 text-sm font-medium text-slate-300 transition hover:border-slate-600 hover:text-slate-100"
              >
                Sign In / Account
              </Link>
            </div>

            {meta && (
              <div className="grid grid-cols-2 gap-3 pt-4 sm:grid-cols-4">
                <div className="rounded-xl border border-slate-800/90 bg-slate-900/50 p-3">
                  <div className="text-[11px] font-mono text-slate-400">PRIMARY MODEL</div>
                  <div className="mt-1 truncate text-xs font-mono font-semibold text-slate-200" title={meta.models.groq_model}>
                    {meta.models.groq_model}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-800/90 bg-slate-900/50 p-3">
                  <div className="text-[11px] font-mono text-slate-400">FALLBACK MODEL</div>
                  <div className="mt-1 truncate text-xs font-mono font-semibold text-slate-200" title={meta.models.gemini_model}>
                    {meta.models.gemini_model}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-800/90 bg-slate-900/50 p-3">
                  <div className="text-[11px] font-mono text-slate-400">RATE LIMIT</div>
                  <div className="mt-1 text-xs font-mono font-semibold text-slate-200">
                    {meta.limits.rate_limit_max_per_hour} req / hr
                  </div>
                </div>
                <div className="rounded-xl border border-slate-800/90 bg-slate-900/50 p-3">
                  <div className="text-[11px] font-mono text-slate-400">TOOL SAFETY</div>
                  <div className="mt-1 text-xs font-mono font-semibold text-emerald-300">
                    {meta.features.demo_mode || !meta.features.live_tools_enabled
                      ? "Simulated [DEMO]"
                      : "Owner Live + Approval"}
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Right Architecture Pipeline Card */}
          <div className="lg:col-span-5">
            <div className="surface-card rounded-2xl p-6 space-y-5">
              <div className="flex items-center justify-between border-b border-slate-800 pb-4">
                <div>
                  <p className="text-xs font-mono uppercase tracking-wider text-cyan-300">
                    Live Topology
                  </p>
                  <h2 className="text-base font-semibold text-slate-100 mt-0.5">
                    LangGraph Orchestration Pipeline
                  </h2>
                </div>
                <Cpu className="h-5 w-5 text-cyan-400" />
              </div>

              <div className="space-y-3">
                {(meta?.agents ?? []).map((agent) => (
                  <div
                    key={agent.key}
                    className="flex items-start gap-3 rounded-xl border border-slate-800/90 bg-slate-950/60 p-3.5 transition hover:border-cyan-500/35"
                  >
                    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-slate-800 bg-slate-900 text-base">
                      {agent.icon || "•"}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-slate-100">{agent.label}</span>
                        <span className="rounded-md bg-slate-800/80 px-2 py-0.5 text-[10px] font-mono text-slate-300">
                          {agent.key}
                        </span>
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-slate-400">
                        {agent.description}
                      </p>
                    </div>
                  </div>
                ))}
                {!meta && (
                  <div className="rounded-xl border border-dashed border-slate-800 p-6 text-center text-xs text-slate-400">
                    Agent capabilities will populate automatically once <code className="font-mono">/meta</code> responds.
                  </div>
                )}
              </div>

              {health && (
                <div className="border-t border-slate-800 pt-4">
                  <div className="mb-2 text-[11px] font-mono uppercase tracking-wider text-slate-400">
                    Infrastructure Health ({health.env})
                  </div>
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                    {Object.entries(health.services).map(([svc, state]) => (
                      <div
                        key={svc}
                        className="rounded-lg border border-slate-800/80 bg-slate-950/70 px-2.5 py-1.5"
                      >
                        <div className="text-[10px] font-mono text-slate-400 uppercase">{svc}</div>
                        <div
                          className={`mt-0.5 truncate text-xs font-mono font-medium ${
                            state === "ok" ? "text-emerald-300" : "text-amber-300"
                          }`}
                          title={state}
                        >
                          {state}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* Enterprise Guarantees Grid */}
      <section className="border-t border-slate-800/70 bg-[#080c17]/70 py-14">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="mb-8 flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
            <div>
              <h2 className="text-xl font-bold text-slate-100 sm:text-2xl">
                Production Security & Cost Architecture
              </h2>
              <p className="text-sm text-slate-400">
                Every guardrail, approval gate, and daily quota is enforced server-side and exposed via{" "}
                <code className="font-mono text-cyan-300">/meta</code>.
              </p>
            </div>
          </div>

          <div className="grid gap-5 md:grid-cols-3">
            <div className="surface-card rounded-2xl p-6 space-y-2.5">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-emerald-300">
                <ShieldCheck className="h-5 w-5" />
              </div>
              <h3 className="text-base font-semibold text-slate-100">
                Human-in-the-Loop Approval Gates
              </h3>
              <p className="text-sm leading-relaxed text-slate-400">
                Outbound emails and calendar events pause behind signed approval cards with{" "}
                {meta ? `${meta.limits.pending_action_ttl_minutes}-minute` : "configured"} expiration,{" "}
                <code className="font-mono text-slate-300">Idempotency-Key</code> replay protection, and public{" "}
                <code className="font-mono text-slate-300">[DEMO]</code> simulation.
              </p>
            </div>

            <div className="surface-card rounded-2xl p-6 space-y-2.5">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-cyan-500/30 bg-cyan-500/10 text-cyan-300">
                <Database className="h-5 w-5" />
              </div>
              <h3 className="text-base font-semibold text-slate-100">
                Multi-Store Per-User Isolation
              </h3>
              <p className="text-sm leading-relaxed text-slate-400">
                PostgreSQL sessions, Redis hot memory windows ({meta?.limits.ui_max_messages ?? "configured"}{" "}
                turns), and Qdrant semantic vectors isolate strictly by verified Supabase{" "}
                <code className="font-mono text-slate-300">user_id</code> with full JSON export and deletion.
              </p>
            </div>

            <div className="surface-card rounded-2xl p-6 space-y-2.5">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-amber-500/30 bg-amber-500/10 text-amber-300">
                <Gauge className="h-5 w-5" />
              </div>
              <h3 className="text-base font-semibold text-slate-100">
                Daily Quotas & Provider Resilience
              </h3>
              <p className="text-sm leading-relaxed text-slate-400">
                Strict daily quotas ({meta?.limits.daily_user_llm_calls_limit ?? "capped"} LLM calls/day,{" "}
                {meta?.limits.max_concurrent_streams_per_user ?? "limited"} concurrent SSE streams) protect cost
                alongside circuit-broken failover and verified citation streaming.
              </p>
            </div>
          </div>

          <div className="mt-6 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800/80 bg-slate-900/40 px-5 py-4 text-xs text-slate-300">
            <div className="flex items-center gap-2.5">
              <Lock className="h-4 w-4 text-cyan-300" />
              <span>
                Default timezone: <strong className="font-mono text-slate-100">{meta?.default_timezone ?? "configured"}</strong> •
                Supported timezones: <strong className="font-mono text-slate-100">{meta?.timezones.length ?? 0}</strong> •
                Max prompt length: <strong className="font-mono text-slate-100">{meta?.limits.max_message_length ?? 0} chars</strong>
              </span>
            </div>
            <Link href={cfg.routes.login} className="font-semibold text-cyan-300 hover:text-cyan-200 transition">
              Configure or launch session →
            </Link>
          </div>
        </div>
      </section>
    </MetaShell>
  );
}
