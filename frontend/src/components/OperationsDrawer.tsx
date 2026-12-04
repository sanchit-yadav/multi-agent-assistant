"use client";

import { useState } from "react";
import {
  Activity,
  CheckCircle2,
  Download,
  FileWarning,
  RefreshCw,
  ShieldCheck,
  Trash2,
  UserCog,
} from "lucide-react";
import type {
  ActionLogItem,
  AuthMeResponse,
  ErrorLogItem,
  MetricsSummaryResponse,
  PendingActionOut,
  UsageCapsResponse,
} from "@/lib/types";
import { ApprovalCard } from "@/components/ApprovalCard";

export type InspectorTab = "approvals" | "telemetry" | "logs" | "account";

interface OperationsDrawerProps {
  activeTab: InspectorTab;
  onTabChange: (tab: InspectorTab) => void;
  authMe: AuthMeResponse | null;
  approvals: PendingActionOut[];
  usageCaps: UsageCapsResponse | null;
  metrics: MetricsSummaryResponse | null;
  actionLogs: ActionLogItem[];
  errorLogs: ErrorLogItem[];
  maintenanceReadOnly: boolean;
  onRefresh: () => Promise<void>;
  onApprove: (actionId: string) => Promise<void>;
  onCancel: (actionId: string) => Promise<void>;
  onExportAccount: () => Promise<void>;
  onDeleteAccount: () => Promise<void>;
}

export function OperationsDrawer({
  activeTab,
  onTabChange,
  authMe,
  approvals,
  usageCaps,
  metrics,
  actionLogs,
  errorLogs,
  maintenanceReadOnly,
  onRefresh,
  onApprove,
  onCancel,
  onExportAccount,
  onDeleteAccount,
}: OperationsDrawerProps) {
  const [refreshing, setRefreshing] = useState(false);
  const [confirmDeleteText, setConfirmDeleteText] = useState("");
  const [deletingAccount, setDeletingAccount] = useState(false);

  const pendingCount = approvals.filter((a) => a.status === "pending").length;

  async function handleRefresh() {
    setRefreshing(true);
    try {
      await onRefresh();
    } finally {
      setRefreshing(false);
    }
  }

  async function handleDelete() {
    setDeletingAccount(true);
    try {
      await onDeleteAccount();
    } finally {
      setDeletingAccount(false);
    }
  }

  return (
    <aside className="flex h-full flex-col border-l border-slate-800/80 bg-[#090e1a]">
      <div className="flex items-center justify-between border-b border-slate-800/80 px-4 py-3">
        <span className="text-xs font-mono uppercase tracking-wider text-slate-300">
          Operations Console
        </span>
        <button
          type="button"
          onClick={handleRefresh}
          disabled={refreshing}
          title="Refresh telemetry and approvals"
          className="rounded-lg border border-slate-800 bg-slate-900 p-1.5 text-slate-300 transition hover:border-slate-600 cursor-pointer"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
        </button>
      </div>

      <div className="grid grid-cols-4 gap-1 border-b border-slate-800/80 bg-slate-950/50 p-1.5 text-[11px]">
        <button
          type="button"
          onClick={() => onTabChange("approvals")}
          className={`rounded-lg py-1.5 font-medium transition cursor-pointer ${
            activeTab === "approvals" ? "bg-slate-800 text-cyan-300" : "text-slate-400 hover:text-slate-200"
          }`}
        >
          Approvals{pendingCount > 0 ? ` (${pendingCount})` : ""}
        </button>
        <button
          type="button"
          onClick={() => onTabChange("telemetry")}
          className={`rounded-lg py-1.5 font-medium transition cursor-pointer ${
            activeTab === "telemetry" ? "bg-slate-800 text-cyan-300" : "text-slate-400 hover:text-slate-200"
          }`}
        >
          Quotas
        </button>
        <button
          type="button"
          onClick={() => onTabChange("logs")}
          className={`rounded-lg py-1.5 font-medium transition cursor-pointer ${
            activeTab === "logs" ? "bg-slate-800 text-cyan-300" : "text-slate-400 hover:text-slate-200"
          }`}
        >
          Logs
        </button>
        <button
          type="button"
          onClick={() => onTabChange("account")}
          className={`rounded-lg py-1.5 font-medium transition cursor-pointer ${
            activeTab === "account" ? "bg-slate-800 text-cyan-300" : "text-slate-400 hover:text-slate-200"
          }`}
        >
          Account
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {activeTab === "approvals" && (
          <div className="space-y-3">
            {approvals.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-800 p-6 text-center text-xs text-slate-500">
                No approval requests yet. Drafted emails or calendar events will appear here for review.
              </div>
            ) : (
              approvals.map((act) => (
                <ApprovalCard
                  key={act.id}
                  action={act}
                  isDemoSession={Boolean(authMe?.is_demo)}
                  maintenanceReadOnly={maintenanceReadOnly}
                  onApprove={onApprove}
                  onCancel={onCancel}
                />
              ))
            )}
          </div>
        )}

        {activeTab === "telemetry" && (
          <div className="space-y-5">
            {/* Daily Caps */}
            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                  Daily Spending Quotas
                </h3>
                {usageCaps && (
                  <span className="text-[10px] font-mono text-slate-500">{usageCaps.date_utc} UTC</span>
                )}
              </div>
              {usageCaps ? (
                <div className="space-y-2.5">
                  {Object.entries(usageCaps.metrics).map(([metric, stat]) => {
                    const pct = stat.user_limit > 0 ? Math.min(100, Math.round((stat.user_used / stat.user_limit) * 100)) : 0;
                    return (
                      <div key={metric} className="rounded-xl border border-slate-800 bg-slate-950/60 p-3 space-y-1.5">
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-mono text-slate-200">{metric}</span>
                          <span className="font-mono text-slate-400">
                            {stat.user_used} / {stat.user_limit}
                          </span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                          <div
                            className={`h-full rounded-full transition-all ${
                              pct >= 90 ? "bg-rose-400" : pct >= 70 ? "bg-amber-400" : "bg-cyan-400"
                            }`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                        <div className="text-[10px] font-mono text-slate-500">
                          App total: {stat.app_used} / {stat.app_limit}
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <p className="text-xs text-slate-500">Quota usage unavailable.</p>
              )}
            </div>

            {/* Cost & Latency Summary */}
            <div className="space-y-2.5 border-t border-slate-800/80 pt-4">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                  Cost & Latency ({metrics?.window_days ?? 7}d)
                </h3>
                <Activity className="h-3.5 w-3.5 text-cyan-400" />
              </div>

              {metrics ? (
                <div className="space-y-3">
                  <div className="grid grid-cols-2 gap-2">
                    <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-2.5">
                      <div className="text-[10px] font-mono text-slate-500">REQUESTS</div>
                      <div className="text-sm font-mono font-semibold text-slate-100 mt-0.5">
                        {metrics.total_requests}
                      </div>
                    </div>
                    <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-2.5">
                      <div className="text-[10px] font-mono text-slate-500">EST. USD COST</div>
                      <div className="text-sm font-mono font-semibold text-emerald-300 mt-0.5">
                        ${metrics.total_cost_usd.toFixed(5)}
                      </div>
                    </div>
                    <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-2.5">
                      <div className="text-[10px] font-mono text-slate-500">TOKENS</div>
                      <div className="text-sm font-mono font-semibold text-slate-100 mt-0.5">
                        {metrics.total_tokens}
                      </div>
                    </div>
                    <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-2.5">
                      <div className="text-[10px] font-mono text-slate-500">FALLBACK RATE</div>
                      <div className="text-sm font-mono font-semibold text-slate-100 mt-0.5">
                        {(metrics.fallback_rate * 100).toFixed(1)}%
                      </div>
                    </div>
                  </div>

                  {metrics.has_estimated_tokens && (
                    <p className="text-[11px] text-amber-300/80">
                      Includes estimated token counts where provider usage headers were unavailable ({metrics.estimated_requests_count} estimated / {metrics.actual_requests_count} actual).
                    </p>
                  )}

                  {Object.entries(metrics.by_agent).map(([agentKey, row]) => (
                    <div key={agentKey} className="rounded-xl border border-slate-800 bg-slate-950/50 p-2.5 text-[11px] font-mono">
                      <div className="flex justify-between text-slate-200 font-semibold">
                        <span>{agentKey}</span>
                        <span>${row.cost_usd.toFixed(5)}</span>
                      </div>
                      <div className="mt-1 text-slate-400">
                        n={row.request_count} • p50 {row.p50_latency_ms}ms • p95 {row.p95_latency_ms}ms
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-slate-500">No metrics recorded yet.</p>
              )}
            </div>
          </div>
        )}

        {activeTab === "logs" && (
          <div className="space-y-4">
            <div className="space-y-2">
              <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-300">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                Recent Audit Logs
              </h3>
              {actionLogs.length === 0 ? (
                <p className="text-xs text-slate-500">No action logs yet.</p>
              ) : (
                <div className="space-y-2">
                  {actionLogs.map((log, i) => (
                    <div key={`${log.timestamp}-${i}`} className="rounded-xl border border-slate-800 bg-slate-950/60 p-2.5 text-xs">
                      <div className="flex items-center justify-between font-mono text-[11px]">
                        <span className="text-cyan-300">{log.agent}</span>
                        <span className={log.status === "error" ? "text-rose-300" : "text-emerald-300"}>
                          {log.action}
                        </span>
                      </div>
                      <p className="mt-1 text-slate-300">{log.detail}</p>
                      <div className="mt-1 text-[10px] font-mono text-slate-500">
                        req:{log.request_id || "-"} {log.client_ip ? `• ip:${log.client_ip}` : ""}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="space-y-2 border-t border-slate-800/80 pt-3">
              <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-300">
                <FileWarning className="h-3.5 w-3.5 text-amber-400" />
                Fallback & Error Logs
              </h3>
              {errorLogs.length === 0 ? (
                <p className="text-xs text-slate-500">Zero provider errors recorded.</p>
              ) : (
                <div className="space-y-2">
                  {errorLogs.map((err, i) => (
                    <div key={`${err.timestamp}-${i}`} className="rounded-xl border border-rose-500/20 bg-rose-500/5 p-2.5 text-xs">
                      <div className="flex justify-between font-mono text-[11px] text-rose-300">
                        <span>{err.agent} ({err.provider})</span>
                        <span>{err.resolved ? "recovered" : "failed"}</span>
                      </div>
                      <p className="mt-1 text-slate-300 break-words">{err.error}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {activeTab === "account" && (
          <div className="space-y-4">
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
                <UserCog className="h-4 w-4 text-cyan-300" />
                Active Session Identity
              </div>
              {authMe ? (
                <div className="space-y-1 text-xs font-mono text-slate-400">
                  <div className="break-all">user_id: <span className="text-slate-200">{authMe.user_id}</span></div>
                  <div>auth_method: <span className="text-slate-200">{authMe.auth_method}</span></div>
                  <div>role: <span className="text-slate-200">{authMe.is_owner ? "owner (live tools)" : authMe.is_demo ? "guest demo" : "authenticated user"}</span></div>
                </div>
              ) : (
                <p className="text-xs text-slate-500">Loading account info...</p>
              )}
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-3">
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
                <ShieldCheck className="h-4 w-4 text-emerald-300" />
                Data Portability (JSON Export)
              </div>
              <p className="text-xs text-slate-400">
                Download your sessions, conversation messages, approvals, usage telemetry, and audit logs.
              </p>
              <button
                type="button"
                onClick={onExportAccount}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-semibold text-slate-100 transition hover:bg-slate-700 cursor-pointer"
              >
                <Download className="h-3.5 w-3.5" />
                Export My Data
              </button>
            </div>

            <div className="rounded-xl border border-rose-500/30 bg-rose-500/5 p-4 space-y-3">
              <div className="flex items-center gap-2 text-xs font-semibold text-rose-200">
                <Trash2 className="h-4 w-4 text-rose-400" />
                Delete Account & All Data
              </div>
              <p className="text-xs text-rose-200/80">
                Permanently deletes Postgres history, Redis hot cache, Qdrant vectors, and Supabase user access. Type <code className="font-mono font-bold">DELETE</code> to confirm.
              </p>
              <input
                type="text"
                value={confirmDeleteText}
                onChange={(e) => setConfirmDeleteText(e.target.value)}
                placeholder="Type DELETE to confirm"
                className="w-full rounded-lg border border-rose-500/30 bg-slate-950 px-3 py-1.5 text-xs text-slate-100 focus:border-rose-400 focus:outline-none"
              />
              <button
                type="button"
                disabled={confirmDeleteText !== "DELETE" || deletingAccount || maintenanceReadOnly}
                onClick={handleDelete}
                className="w-full rounded-lg bg-rose-500 px-3 py-2 text-xs font-semibold text-white transition hover:bg-rose-400 disabled:opacity-40 cursor-pointer"
              >
                {deletingAccount ? "Deleting All Stores..." : "Permanently Delete Account"}
              </button>
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}
