"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  Bot,
  Check,
  Edit3,
  LogOut,
  Menu,
  MessageSquare,
  PanelRight,
  Plus,
  Send,
  ShieldCheck,
  Square,
  Trash2,
  X,
} from "lucide-react";
import {
  ApiClientError,
  approveAction,
  cancelAction,
  deleteAccountData,
  deleteSessionMemory,
  exportAccountData,
  getAuthMe,
  getClientMeta,
  getMetricsSummary,
  getSessionMemory,
  getUsageCaps,
  listActionLogs,
  listApprovals,
  listErrorLogs,
  listSessions,
  renameSession,
  streamChat,
} from "@/lib/api";
import { getFrontendConfig } from "@/lib/config";
import { resolveActiveBearerToken, signOutAllSessions } from "@/lib/session-store";
import type {
  ActionLogItem,
  AuthMeResponse,
  ErrorLogItem,
  MetaResponse,
  MetricsSummaryResponse,
  PendingActionOut,
  SessionSummary,
  UsageCapsResponse,
} from "@/lib/types";
import { ApprovalCard } from "@/components/ApprovalCard";
import { MarkdownText } from "@/components/MarkdownText";
import { OperationsDrawer, type InspectorTab } from "@/components/OperationsDrawer";

interface ChatTurn {
  id: string;
  role: "user" | "assistant" | string;
  agent: string;
  content: string;
  statusNote?: string;
  pendingActions?: PendingActionOut[];
}

interface WorkspaceClientProps {
  initialMeta: MetaResponse | null;
}

function makeThreadId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `sess_${crypto.randomUUID().replace(/-/g, "").slice(0, 12)}`;
  }
  return `sess_${Date.now().toString(36)}`;
}

export function WorkspaceClient({ initialMeta }: WorkspaceClientProps) {
  const router = useRouter();
  const cfg = getFrontendConfig();

  const [meta, setMeta] = useState<MetaResponse | null>(initialMeta);
  const [token, setToken] = useState<string | null>(null);
  const [authMe, setAuthMe] = useState<AuthMeResponse | null>(null);
  const [bootError, setBootError] = useState<string | null>(null);

  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string>(makeThreadId);
  const [messages, setMessages] = useState<ChatTurn[]>([]);
  const [loadingMessages, setLoadingMessages] = useState(false);

  const [agentMode, setAgentMode] = useState<string>("auto");
  const [timezone, setTimezone] = useState<string>(initialMeta?.default_timezone ?? "");
  const [composerText, setComposerText] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const turnSeqRef = useRef<number>(0);

  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");

  const [approvals, setApprovals] = useState<PendingActionOut[]>([]);
  const [usageCaps, setUsageCaps] = useState<UsageCapsResponse | null>(null);
  const [metrics, setMetrics] = useState<MetricsSummaryResponse | null>(null);
  const [actionLogs, setActionLogs] = useState<ActionLogItem[]>([]);
  const [errorLogs, setErrorLogs] = useState<ErrorLogItem[]>([]);

  const [inspectorTab, setInspectorTab] = useState<InspectorTab>("approvals");
  const [showSidebarMobile, setShowSidebarMobile] = useState(false);
  const [showInspector, setShowInspector] = useState(false);

  const agentByKey = useMemo(() => {
    const map = new Map<string, { label: string; icon: string }>();
    for (const ag of meta?.agents ?? []) {
      map.set(ag.key, { label: ag.label, icon: ag.icon });
    }
    return map;
  }, [meta]);

  const refreshAllOperations = useCallback(
    async (tok: string, activeMeta: MetaResponse | null) => {
      const pageLim = activeMeta?.limits.pagination_default_limit ?? cfg.logsPollLimit;
      const [appr, caps, met, acts, errs, sessResp] = await Promise.all([
        listApprovals(tok, pageLim).catch(() => []),
        getUsageCaps(tok).catch(() => null),
        getMetricsSummary(tok, cfg.metricsDefaultWindowDays).catch(() => null),
        listActionLogs(tok, cfg.logsPollLimit).catch(() => []),
        listErrorLogs(tok, cfg.logsPollLimit).catch(() => []),
        listSessions(tok, pageLim).catch(() => null),
      ]);
      setApprovals(appr);
      if (caps) setUsageCaps(caps);
      if (met) setMetrics(met);
      setActionLogs(acts);
      setErrorLogs(errs);
      if (sessResp) setSessions(sessResp.sessions);
    },
    [cfg.logsPollLimit, cfg.metricsDefaultWindowDays]
  );

  // Bootstrap meta + auth + initial sessions & telemetry
  useEffect(() => {
    let active = true;
    async function init() {
      try {
        const resolvedMeta = meta ?? (await getClientMeta());
        if (!active) return;
        setMeta(resolvedMeta);
        setTimezone((prev) => prev || resolvedMeta.default_timezone);

        const activeAuth = await resolveActiveBearerToken();
        if (!activeAuth) {
          router.replace(cfg.routes.login);
          return;
        }
        const me = await getAuthMe(activeAuth.token);
        if (!active) return;
        setToken(activeAuth.token);
        setAuthMe(me);

        await refreshAllOperations(activeAuth.token, resolvedMeta);
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiClientError && err.status === 401) {
          await signOutAllSessions();
          router.replace(cfg.routes.login);
          return;
        }
        setBootError(err instanceof Error ? err.message : "Failed to initialize workspace.");
      }
    }
    void init();
    return () => {
      active = false;
    };
  }, [cfg.routes.login, meta, refreshAllOperations, router]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streaming]);

  async function selectThread(sessionId: string) {
    if (!token || streaming) return;
    setActiveSessionId(sessionId);
    setShowSidebarMobile(false);
    setChatError(null);
    setLoadingMessages(true);
    try {
      const memLim = meta?.limits.pagination_max_limit ?? cfg.logsPollLimit;
      const mem = await getSessionMemory(token, sessionId, memLim);
      setMessages(
        mem.messages.map((m) => ({
          id: String(m.id),
          role: m.role,
          agent: m.agent,
          content: m.content,
        }))
      );
    } catch (err) {
      setChatError(err instanceof ApiClientError ? err.detail : "Unable to load thread history.");
    } finally {
      setLoadingMessages(false);
    }
  }

  function handleNewThread() {
    if (streaming) return;
    setActiveSessionId(makeThreadId());
    setMessages([]);
    setChatError(null);
    setShowSidebarMobile(false);
  }

  async function handleSaveRename(sessionId: string) {
    if (!token || !editingTitle.trim()) {
      setEditingSessionId(null);
      return;
    }
    try {
      const updated = await renameSession(token, sessionId, editingTitle.trim());
      setSessions((prev) =>
        prev.map((s) => (s.session_id === sessionId ? { ...s, title: updated.title } : s))
      );
    } catch (err) {
      setChatError(err instanceof ApiClientError ? err.detail : "Could not rename thread.");
    } finally {
      setEditingSessionId(null);
    }
  }

  async function handleDeleteThread(sessionId: string) {
    if (!token || streaming) return;
    try {
      await deleteSessionMemory(token, sessionId);
      setSessions((prev) => prev.filter((s) => s.session_id !== sessionId));
      if (sessionId === activeSessionId) {
        setActiveSessionId(makeThreadId());
        setMessages([]);
      }
    } catch (err) {
      setChatError(err instanceof ApiClientError ? err.detail : "Failed to delete thread.");
    }
  }

  async function handleSendMessage(promptOverride?: string) {
    const prompt = (promptOverride ?? composerText).trim();
    if (!prompt || !token || streaming) return;

    const maxLen = meta?.limits.max_message_length;
    if (maxLen && prompt.length > maxLen) {
      setChatError(`Message exceeds max length (${maxLen} characters).`);
      return;
    }

    setChatError(null);
    if (!promptOverride) setComposerText("");

    const seq = ++turnSeqRef.current;
    const userTurn: ChatTurn = {
      id: `u-${seq}`,
      role: "user",
      agent: agentMode,
      content: prompt,
    };
    const assistantTurnId = `a-${seq}`;
    const placeholder: ChatTurn = {
      id: assistantTurnId,
      role: "assistant",
      agent: agentMode,
      content: "",
      statusNote: "Routing request...",
      pendingActions: [],
    };

    setMessages((prev) => [...prev, userTurn, placeholder]);
    setStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamChat({
        token,
        message: prompt,
        sessionId: activeSessionId,
        agentMode,
        timezone: timezone || meta?.default_timezone || "",
        signal: controller.signal,
        onEvent: (ev) => {
          setMessages((prev) =>
            prev.map((turn) => {
              if (turn.id !== assistantTurnId) return turn;
              if (ev.type === "routing") {
                return { ...turn, statusNote: "Routing to best specialized agent..." };
              }
              if (ev.type === "agent_start") {
                return {
                  ...turn,
                  agent: ev.agent || turn.agent,
                  statusNote: ev.agent_name ? `Running ${ev.agent_name}...` : "Generating...",
                };
              }
              if (ev.type === "collab_handoff") {
                return {
                  ...turn,
                  statusNote: `Collaborating -> ${ev.agent_name || ev.agent || "next agent"}...`,
                };
              }
              if (ev.type === "token" && ev.token) {
                return {
                  ...turn,
                  content: turn.content + ev.token,
                  statusNote: undefined,
                };
              }
              if (ev.type === "pending_action" && ev.pending_action) {
                const pa = ev.pending_action;
                const existing = turn.pendingActions ?? [];
                if (existing.some((x) => x.id === pa.id)) return turn;
                return {
                  ...turn,
                  pendingActions: [...existing, pa],
                };
              }
              if (ev.type === "done") {
                return {
                  ...turn,
                  agent: ev.step1_agent || ev.agent_name || turn.agent,
                  statusNote: ev.provider ? `${ev.provider} • ${ev.latency_ms ?? 0}ms` : undefined,
                  pendingActions:
                    ev.pending_actions && ev.pending_actions.length > 0
                      ? ev.pending_actions
                      : turn.pendingActions,
                };
              }
              if (ev.type === "error") {
                return {
                  ...turn,
                  statusNote: undefined,
                  content: turn.content || `Error: ${ev.detail || "Request failed."}`,
                };
              }
              return turn;
            })
          );
        },
      });
      await refreshAllOperations(token, meta);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        setMessages((prev) =>
          prev.map((t) => (t.id === assistantTurnId ? { ...t, statusNote: "Stopped" } : t))
        );
      } else {
        const msg = err instanceof ApiClientError ? err.detail : err instanceof Error ? err.message : "Chat request failed.";
        setChatError(msg);
        if (!promptOverride) setComposerText(prompt);
        setMessages((prev) => prev.filter((t) => t.id !== assistantTurnId || t.content.length > 0));
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  }

  async function handleApproveAction(actionId: string) {
    if (!token) return;
    setChatError(null);
    try {
      const updated = await approveAction(token, actionId);
      setApprovals((prev) => prev.map((a) => (a.id === actionId ? updated : a)));
      setMessages((prev) =>
        prev.map((m) => ({
          ...m,
          pendingActions: m.pendingActions?.map((pa) => (pa.id === actionId ? updated : pa)),
        }))
      );
      await refreshAllOperations(token, meta);
    } catch (err) {
      setChatError(err instanceof ApiClientError ? err.detail : "Approval failed.");
    }
  }

  async function handleCancelAction(actionId: string) {
    if (!token) return;
    setChatError(null);
    try {
      const updated = await cancelAction(token, actionId);
      setApprovals((prev) => prev.map((a) => (a.id === actionId ? updated : a)));
      setMessages((prev) =>
        prev.map((m) => ({
          ...m,
          pendingActions: m.pendingActions?.map((pa) => (pa.id === actionId ? updated : pa)),
        }))
      );
    } catch (err) {
      setChatError(err instanceof ApiClientError ? err.detail : "Cancellation failed.");
    }
  }

  async function handleExportAccount() {
    if (!token) return;
    try {
      const data = await exportAccountData(token);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `account-export-${authMe?.user_id ?? "user"}.json`;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setChatError(err instanceof ApiClientError ? err.detail : "Failed to export account data.");
    }
  }

  async function handleDeleteAccount() {
    if (!token) return;
    try {
      const res = await deleteAccountData(token);
      if (res.partial_failure) {
        setChatError(`Account deleted with partial notices: ${JSON.stringify(res.errors)}`);
      }
      await signOutAllSessions();
      router.replace("/");
    } catch (err) {
      setChatError(err instanceof ApiClientError ? err.detail : "Failed to delete account.");
    }
  }

  async function handleSignOut() {
    await signOutAllSessions();
    router.replace(cfg.routes.login);
  }

  const maintenanceReadOnly = Boolean(meta?.features.maintenance_read_only);
  const pendingTotal = approvals.filter((a) => a.status === "pending").length;

  return (
    <div className="flex h-screen w-full overflow-hidden bg-[#070a12] text-slate-100">
      {/* Mobile Sidebar Backdrop */}
      {showSidebarMobile && (
        <div
          className="fixed inset-0 z-30 bg-black/60 lg:hidden"
          onClick={() => setShowSidebarMobile(false)}
        />
      )}

      {/* Left Sidebar: Threads & Account */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-72 flex-col border-r border-slate-800/80 bg-[#090e1a] transition-transform lg:static lg:translate-x-0 ${
          showSidebarMobile ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex items-center justify-between border-b border-slate-800/80 px-4 py-3.5">
          <Link href="/" className="min-w-0">
            <div className="truncate text-sm font-bold text-slate-100">
              {meta?.app_name ?? "Workspace"}
            </div>
            <div className="text-[11px] font-mono text-slate-400">
              {meta ? `v${meta.app_version}` : cfg.apiUrl}
            </div>
          </Link>
          <button
            type="button"
            onClick={handleNewThread}
            disabled={streaming}
            className="inline-flex items-center gap-1 rounded-lg bg-cyan-400 px-2.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-300 disabled:opacity-50 cursor-pointer"
          >
            <Plus className="h-3.5 w-3.5" />
            New
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-3 space-y-1.5">
          <div className="px-2 pb-1 text-[10px] font-mono uppercase tracking-wider text-slate-500">
            Threads ({sessions.length})
          </div>
          {sessions.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-800 p-4 text-xs text-slate-500">
              Start a conversation to save your thread history automatically.
            </div>
          ) : (
            sessions.map((s) => {
              const isActive = s.session_id === activeSessionId;
              const isEditing = editingSessionId === s.session_id;
              return (
                <div
                  key={s.session_id}
                  className={`group flex items-center gap-2 rounded-xl px-3 py-2 text-xs transition ${
                    isActive
                      ? "border border-cyan-500/35 bg-cyan-500/10 text-slate-100"
                      : "border border-transparent text-slate-300 hover:bg-slate-900"
                  }`}
                >
                  <MessageSquare className="h-3.5 w-3.5 shrink-0 text-slate-500" />
                  {isEditing ? (
                    <div className="flex flex-1 items-center gap-1">
                      <input
                        type="text"
                        value={editingTitle}
                        onChange={(e) => setEditingTitle(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") void handleSaveRename(s.session_id);
                          if (e.key === "Escape") setEditingSessionId(null);
                        }}
                        autoFocus
                        className="w-full rounded bg-slate-950 px-1.5 py-0.5 text-xs text-slate-100 focus:outline-none"
                      />
                      <button
                        type="button"
                        onClick={() => handleSaveRename(s.session_id)}
                        className="text-emerald-400 cursor-pointer"
                      >
                        <Check className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingSessionId(null)}
                        className="text-slate-400 cursor-pointer"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ) : (
                    <>
                      <button
                        type="button"
                        onClick={() => void selectThread(s.session_id)}
                        className="flex-1 truncate text-left cursor-pointer"
                        title={s.title}
                      >
                        {s.title}
                      </button>
                      <div className="hidden items-center gap-1 group-hover:flex">
                        <button
                          type="button"
                          onClick={() => {
                            setEditingSessionId(s.session_id);
                            setEditingTitle(s.title);
                          }}
                          title="Rename thread"
                          className="p-1 text-slate-400 hover:text-slate-200 cursor-pointer"
                        >
                          <Edit3 className="h-3 w-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDeleteThread(s.session_id)}
                          title="Delete thread"
                          className="p-1 text-slate-400 hover:text-rose-300 cursor-pointer"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    </>
                  )}
                </div>
              );
            })
          )}
        </div>

        <div className="border-t border-slate-800/80 p-3 space-y-2">
          {authMe && (
            <div className="rounded-xl border border-slate-800 bg-slate-950/60 px-3 py-2 text-[11px]">
              <div className="flex items-center justify-between">
                <span className="font-mono text-slate-300 truncate max-w-[140px]">
                  {authMe.user_id}
                </span>
                <span
                  className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${
                    authMe.is_owner
                      ? "bg-emerald-500/15 text-emerald-300"
                      : authMe.is_demo
                      ? "bg-cyan-500/15 text-cyan-300"
                      : "bg-slate-800 text-slate-300"
                  }`}
                >
                  {authMe.is_owner ? "OWNER" : authMe.is_demo ? "GUEST" : "USER"}
                </span>
              </div>
            </div>
          )}
          <button
            type="button"
            onClick={handleSignOut}
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-800 bg-slate-900/70 px-3 py-2 text-xs font-medium text-slate-300 transition hover:border-slate-600 hover:text-slate-100 cursor-pointer"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Center Chat Area */}
      <main className="flex min-w-0 flex-1 flex-col">
        {/* Top Controls Bar */}
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 bg-[#080c17] px-4 py-2.5">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setShowSidebarMobile(true)}
              className="rounded-lg border border-slate-800 p-1.5 text-slate-300 lg:hidden cursor-pointer"
            >
              <Menu className="h-4 w-4" />
            </button>

            <select
              aria-label="Agent Mode"
              value={agentMode}
              onChange={(e) => setAgentMode(e.target.value)}
              className="rounded-lg border border-slate-700/80 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100 focus:border-cyan-400 focus:outline-none"
            >
              <option value="auto">Auto Router</option>
              {(meta?.agents ?? []).map((ag) => (
                <option key={ag.key} value={ag.key}>
                  {ag.icon ? `${ag.icon} ` : ""}
                  {ag.label}
                </option>
              ))}
            </select>

            <select
              aria-label="Timezone"
              value={timezone}
              onChange={(e) => setTimezone(e.target.value)}
              className="hidden sm:block max-w-[180px] rounded-lg border border-slate-700/80 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200 focus:border-cyan-400 focus:outline-none"
            >
              {(meta?.timezones ?? []).map((tz) => (
                <option key={tz} value={tz}>
                  {tz}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-2">
            {meta && (
              <span className="hidden md:inline-flex items-center gap-1.5 rounded-full border border-slate-800 bg-slate-900/70 px-2.5 py-1 text-[11px] font-mono text-slate-300">
                <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
                {meta.features.demo_mode || !meta.features.live_tools_enabled || authMe?.is_demo
                  ? "Simulated [DEMO] Writes"
                  : authMe?.is_owner
                  ? "Owner Live Mode"
                  : "User Isolation Mode"}
              </span>
            )}
            <button
              type="button"
              onClick={() => setShowInspector((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-slate-500 cursor-pointer"
            >
              <PanelRight className="h-3.5 w-3.5" />
              Console
              {pendingTotal > 0 && (
                <span className="rounded-full bg-amber-400 px-1.5 text-[10px] font-bold text-slate-950">
                  {pendingTotal}
                </span>
              )}
            </button>
          </div>
        </header>

        {/* Banner Messages */}
        {bootError && (
          <div className="border-b border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
            {bootError}
          </div>
        )}
        {maintenanceReadOnly && (
          <div className="border-b border-amber-500/40 bg-amber-500/10 px-4 py-2 text-xs text-amber-200">
            Maintenance read-only mode is active. Sending new messages and mutating approvals are temporarily disabled.
          </div>
        )}

        {/* Messages Viewport */}
        <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-8">
          <div className={`mx-auto space-y-5 transition-all ${showInspector ? "max-w-3xl" : "max-w-5xl"}`}>
            {loadingMessages ? (
              <div className="py-12 text-center text-xs font-mono text-slate-500">
                Loading thread messages...
              </div>
            ) : messages.length === 0 ? (
              <div className="py-10 space-y-6">
                <div className="text-center space-y-2">
                  <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl border border-cyan-500/30 bg-cyan-500/10 text-cyan-300">
                    <Bot className="h-6 w-6" />
                  </div>
                  <h2 className="text-lg font-bold text-slate-100">
                    {meta ? meta.app_name : "Ready"}
                  </h2>
                  <p className="mx-auto max-w-md text-xs text-slate-400">
                    {meta?.app_description}
                  </p>
                </div>

                {cfg.demoPrompts.length > 0 && (
                  <div className="grid gap-2.5 sm:grid-cols-2">
                    {cfg.demoPrompts.map((sample) => (
                      <button
                        key={sample}
                        type="button"
                        disabled={maintenanceReadOnly}
                        onClick={() => void handleSendMessage(sample)}
                        className="rounded-xl border border-slate-800 bg-slate-900/50 p-3.5 text-left text-xs leading-relaxed text-slate-300 transition hover:border-cyan-500/40 hover:bg-slate-900 cursor-pointer disabled:opacity-50"
                      >
                        {sample}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              messages.map((turn) => {
                const isUser = turn.role === "user";
                const agentMeta = agentByKey.get(turn.agent);
                return (
                  <div
                    key={turn.id}
                    className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}
                  >
                    {!isUser && (
                      <div className="mb-1.5 flex items-center gap-2 text-[11px] font-mono text-slate-400">
                        <span>{agentMeta?.icon || "•"}</span>
                        <span className="text-cyan-300">{agentMeta?.label || turn.agent}</span>
                        {turn.statusNote && <span className="text-slate-500">• {turn.statusNote}</span>}
                      </div>
                    )}

                    <div
                      className={`rounded-2xl ${
                        isUser
                          ? "max-w-[85%] bg-cyan-500/15 border border-cyan-500/30 px-4 py-3 text-slate-100 text-sm"
                          : "surface-card w-full px-5 py-4"
                      }`}
                    >
                      {isUser ? (
                        <p className="whitespace-pre-wrap leading-relaxed">{turn.content}</p>
                      ) : turn.content ? (
                        <MarkdownText content={turn.content} />
                      ) : (
                        <span className="text-xs font-mono text-slate-400 animate-pulse">
                          {turn.statusNote || "Thinking..."}
                        </span>
                      )}
                    </div>

                    {turn.pendingActions && turn.pendingActions.length > 0 && (
                      <div className="mt-3 w-full space-y-2.5">
                        {turn.pendingActions.map((pa) => (
                          <ApprovalCard
                            key={pa.id}
                            action={pa}
                            isDemoSession={Boolean(authMe?.is_demo)}
                            maintenanceReadOnly={maintenanceReadOnly}
                            onApprove={handleApproveAction}
                            onCancel={handleCancelAction}
                          />
                        ))}
                      </div>
                    )}
                  </div>
                );
              })
            )}
            <div ref={bottomRef} />
          </div>
        </div>

        {/* Error Toast + Composer */}
        <div className="border-t border-slate-800/80 bg-[#080c17] px-4 py-3 sm:px-8">
          <div className={`mx-auto space-y-2 transition-all ${showInspector ? "max-w-3xl" : "max-w-5xl"}`}>
            {chatError && (
              <div className="flex items-center gap-2 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
                <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
                <span className="flex-1">{chatError}</span>
                <button
                  type="button"
                  onClick={() => setChatError(null)}
                  className="text-rose-300 hover:text-white cursor-pointer"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                void handleSendMessage();
              }}
              className="flex items-end gap-2.5 rounded-2xl border border-slate-700/80 bg-slate-900/70 p-2 focus-within:border-cyan-400/70"
            >
              <textarea
                rows={2}
                value={composerText}
                onChange={(e) => setComposerText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void handleSendMessage();
                  }
                }}
                disabled={maintenanceReadOnly}
                placeholder="Ask Research, Email, Calendar, or Travel agents..."
                className="max-h-40 min-h-[44px] flex-1 resize-none bg-transparent px-2 py-1.5 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none disabled:opacity-50"
              />

              {streaming ? (
                <button
                  type="button"
                  onClick={() => abortRef.current?.abort()}
                  className="inline-flex h-10 items-center gap-1.5 rounded-xl bg-rose-500 px-3.5 text-xs font-semibold text-white hover:bg-rose-400 cursor-pointer"
                >
                  <Square className="h-3.5 w-3.5 fill-current" />
                  Stop
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={!composerText.trim() || maintenanceReadOnly}
                  className="inline-flex h-10 items-center gap-1.5 rounded-xl bg-cyan-400 px-4 text-xs font-semibold text-slate-950 transition hover:bg-cyan-300 disabled:opacity-40 cursor-pointer"
                >
                  <Send className="h-3.5 w-3.5" />
                  Send
                </button>
              )}
            </form>

            <div className="flex items-center justify-between px-1 text-[10px] font-mono text-slate-500">
              <span>Thread: {activeSessionId}</span>
              <span>
                {composerText.length} / {meta?.limits.max_message_length ?? "..."} chars
              </span>
            </div>
          </div>
        </div>
      </main>

      {/* Right Operations Drawer */}
      {showInspector && (
        <div className="fixed inset-y-0 right-0 z-50 w-80 max-w-[92vw] shadow-2xl lg:static lg:z-auto xl:w-96 shrink-0">
          <OperationsDrawer
            activeTab={inspectorTab}
            onTabChange={setInspectorTab}
            authMe={authMe}
            approvals={approvals}
            usageCaps={usageCaps}
            metrics={metrics}
            actionLogs={actionLogs}
            errorLogs={errorLogs}
            maintenanceReadOnly={maintenanceReadOnly}
            onRefresh={() => (token ? refreshAllOperations(token, meta) : Promise.resolve())}
            onApprove={handleApproveAction}
            onCancel={handleCancelAction}
            onExportAccount={handleExportAccount}
            onDeleteAccount={handleDeleteAccount}
          />
        </div>
      )}
    </div>
  );
}
