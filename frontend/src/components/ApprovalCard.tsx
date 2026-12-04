"use client";

import { useState } from "react";
import { Check, Clock, ShieldAlert, X } from "lucide-react";
import type { PendingActionOut } from "@/lib/types";

interface ApprovalCardProps {
  action: PendingActionOut;
  isDemoSession: boolean;
  maintenanceReadOnly: boolean;
  onApprove: (actionId: string) => Promise<void>;
  onCancel: (actionId: string) => Promise<void>;
}

const STATUS_BADGE: Record<string, string> = {
  pending: "border-amber-500/40 bg-amber-500/10 text-amber-300",
  executing: "border-cyan-500/40 bg-cyan-500/10 text-cyan-300",
  executed: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300",
  cancelled: "border-slate-600/60 bg-slate-800/70 text-slate-400",
  failed: "border-rose-500/40 bg-rose-500/10 text-rose-300",
  expired: "border-slate-700 bg-slate-900 text-slate-500",
};

export function ApprovalCard({
  action,
  isDemoSession,
  maintenanceReadOnly,
  onApprove,
  onCancel,
}: ApprovalCardProps) {
  const [busy, setBusy] = useState<"approve" | "cancel" | null>(null);
  const badgeClass = STATUS_BADGE[action.status] ?? STATUS_BADGE.pending;
  const isPending = action.status === "pending";

  async function runApprove() {
    setBusy("approve");
    try {
      await onApprove(action.id);
    } finally {
      setBusy(null);
    }
  }

  async function runCancel() {
    setBusy("cancel");
    try {
      await onCancel(action.id);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="rounded-xl border border-slate-700/80 bg-slate-900/75 p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ShieldAlert className="h-4 w-4 text-amber-300" />
          <span className="text-xs font-mono font-semibold text-slate-100 uppercase">
            {action.action_type}
          </span>
          {isDemoSession && (
            <span className="rounded bg-cyan-500/15 px-1.5 py-0.5 text-[10px] font-mono text-cyan-300">
              SIMULATED [DEMO]
            </span>
          )}
        </div>
        <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-mono ${badgeClass}`}>
          {action.status}
        </span>
      </div>

      <p className="text-xs leading-relaxed text-slate-300">{action.preview}</p>

      <div className="flex flex-wrap items-center gap-3 text-[10px] font-mono text-slate-500">
        <span className="inline-flex items-center gap-1">
          <Clock className="h-3 w-3" />
          req:{action.request_id || "-"}
        </span>
        {action.client_ip && <span>ip:{action.client_ip}</span>}
        <span>agent:{action.agent}</span>
      </div>

      {action.result_text && (
        <div className="rounded-lg border border-slate-800 bg-slate-950/80 p-2.5 text-xs text-slate-300">
          {action.result_text}
        </div>
      )}

      {isPending && (
        <div className="flex items-center gap-2 pt-1">
          <button
            type="button"
            disabled={busy !== null || maintenanceReadOnly}
            onClick={runApprove}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50 cursor-pointer"
          >
            <Check className="h-3.5 w-3.5" />
            {busy === "approve" ? "Executing..." : "Approve"}
          </button>
          <button
            type="button"
            disabled={busy !== null || maintenanceReadOnly}
            onClick={runCancel}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-slate-700 disabled:opacity-50 cursor-pointer"
          >
            <X className="h-3.5 w-3.5" />
            {busy === "cancel" ? "Cancelling..." : "Cancel"}
          </button>
        </div>
      )}
    </div>
  );
}
