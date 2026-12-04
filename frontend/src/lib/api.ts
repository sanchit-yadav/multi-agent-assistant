import { getFrontendConfig } from "@/lib/config";
import type {
  AccountDeleteResponse,
  AccountExportResponse,
  ActionLogItem,
  AuthMeResponse,
  DemoAuthResponse,
  ErrorLogItem,
  HealthResponse,
  MetaResponse,
  MetricsSummaryResponse,
  PendingActionOut,
  SessionListResponse,
  SessionMemoryResponse,
  SessionSummary,
  StreamEventPayload,
  UsageCapsResponse,
} from "@/lib/types";

export class ApiClientError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiClientError";
    this.status = status;
    this.detail = detail;
  }
}

function makeHeaders(token?: string, extra?: Record<string, string>): Headers {
  const headers = new Headers(extra);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  return headers;
}

async function parseErrorDetail(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: string; message?: string };
    if (body?.detail) return body.detail;
    if (body?.message) return body.message;
  } catch {
    // Fallback to HTTP status text
  }
  return `Request failed with HTTP ${res.status}`;
}

async function requestJson<T>(
  path: string,
  options: {
    method?: string;
    token?: string;
    body?: unknown;
    idempotencyKey?: string;
  } = {}
): Promise<T> {
  const cfg = getFrontendConfig();
  const headers = makeHeaders(options.token);
  if (options.body !== undefined) {
    headers.set("Content-Type", "application/json");
  }
  if (options.idempotencyKey) {
    headers.set("Idempotency-Key", options.idempotencyKey);
  }

  const res = await fetch(`${cfg.apiUrl}${path}`, {
    method: options.method ?? "GET",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    signal: AbortSignal.timeout(cfg.timeouts.requestMs),
  });

  if (!res.ok) {
    throw new ApiClientError(res.status, await parseErrorDetail(res));
  }
  return (await res.json()) as T;
}

export function createIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export async function getClientMeta(): Promise<MetaResponse> {
  return requestJson<MetaResponse>("/meta");
}

export async function getClientHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/health");
}

export async function startGuestDemo(): Promise<DemoAuthResponse> {
  return requestJson<DemoAuthResponse>("/auth/demo", { method: "POST" });
}

export async function getAuthMe(token: string): Promise<AuthMeResponse> {
  return requestJson<AuthMeResponse>("/auth/me", { token });
}

export async function listSessions(
  token: string,
  limit: number,
  offset = 0
): Promise<SessionListResponse> {
  const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  return requestJson<SessionListResponse>(`/sessions?${qs.toString()}`, { token });
}

export async function renameSession(
  token: string,
  sessionId: string,
  title: string
): Promise<SessionSummary> {
  return requestJson<SessionSummary>(`/sessions/${encodeURIComponent(sessionId)}`, {
    method: "PATCH",
    token,
    body: { title },
  });
}

export async function getSessionMemory(
  token: string,
  sessionId: string,
  limit: number,
  offset = 0
): Promise<SessionMemoryResponse> {
  const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  return requestJson<SessionMemoryResponse>(
    `/memory/${encodeURIComponent(sessionId)}?${qs.toString()}`,
    { token }
  );
}

export async function deleteSessionMemory(token: string, sessionId: string): Promise<void> {
  await requestJson<Record<string, unknown>>(`/memory/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
    token,
  });
}

export async function listApprovals(
  token: string,
  limit: number,
  statusFilter?: string
): Promise<PendingActionOut[]> {
  const qs = new URLSearchParams({ limit: String(limit) });
  if (statusFilter) qs.set("status", statusFilter);
  return requestJson<PendingActionOut[]>(`/approvals?${qs.toString()}`, { token });
}

export async function approveAction(token: string, actionId: string): Promise<PendingActionOut> {
  return requestJson<PendingActionOut>(`/approvals/${encodeURIComponent(actionId)}/approve`, {
    method: "POST",
    token,
    idempotencyKey: createIdempotencyKey(),
  });
}

export async function cancelAction(token: string, actionId: string): Promise<PendingActionOut> {
  return requestJson<PendingActionOut>(`/approvals/${encodeURIComponent(actionId)}/cancel`, {
    method: "POST",
    token,
  });
}

export async function listActionLogs(token: string, limit: number): Promise<ActionLogItem[]> {
  const qs = new URLSearchParams({ limit: String(limit) });
  return requestJson<ActionLogItem[]>(`/logs/actions?${qs.toString()}`, { token });
}

export async function listErrorLogs(token: string, limit: number): Promise<ErrorLogItem[]> {
  const qs = new URLSearchParams({ limit: String(limit) });
  return requestJson<ErrorLogItem[]>(`/logs/errors?${qs.toString()}`, { token });
}

export async function getUsageCaps(token: string): Promise<UsageCapsResponse> {
  return requestJson<UsageCapsResponse>("/usage/caps", { token });
}

export async function getMetricsSummary(
  token: string,
  windowDays: number
): Promise<MetricsSummaryResponse> {
  const qs = new URLSearchParams({ window_days: String(windowDays) });
  return requestJson<MetricsSummaryResponse>(`/metrics/summary?${qs.toString()}`, { token });
}

export async function exportAccountData(token: string): Promise<AccountExportResponse> {
  return requestJson<AccountExportResponse>("/account/export", { token });
}

export async function deleteAccountData(token: string): Promise<AccountDeleteResponse> {
  return requestJson<AccountDeleteResponse>("/account", {
    method: "DELETE",
    token,
  });
}

export async function streamChat(params: {
  token: string;
  message: string;
  sessionId: string;
  agentMode: string;
  timezone: string;
  idempotencyKey?: string;
  onEvent: (event: StreamEventPayload) => void;
  signal?: AbortSignal;
}): Promise<void> {
  const cfg = getFrontendConfig();
  const timeoutSignal = AbortSignal.timeout(cfg.timeouts.streamMs);
  const combinedSignal = params.signal
    ? AbortSignal.any([params.signal, timeoutSignal])
    : timeoutSignal;

  const headers = makeHeaders(params.token, {
    "Content-Type": "application/json",
    "Idempotency-Key": params.idempotencyKey ?? createIdempotencyKey(),
  });

  const res = await fetch(`${cfg.apiUrl}/chat/stream`, {
    method: "POST",
    headers,
    body: JSON.stringify({
      message: params.message,
      session_id: params.sessionId,
      agent_mode: params.agentMode,
      timezone: params.timezone,
    }),
    signal: combinedSignal,
  });

  if (!res.ok) {
    throw new ApiClientError(res.status, await parseErrorDetail(res));
  }

  if (!res.body) {
    throw new ApiClientError(500, "Backend stream response did not include a readable body.");
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line.startsWith("data:")) continue;
      const jsonText = line.slice(5).trim();
      if (!jsonText) continue;
      try {
        const parsed = JSON.parse(jsonText) as StreamEventPayload;
        params.onEvent(parsed);
      } catch {
        // Ignore partial or malformed keep-alive frames
      }
    }
  }

  const trailing = buffer.trim();
  if (trailing.startsWith("data:")) {
    const jsonText = trailing.slice(5).trim();
    if (jsonText) {
      try {
        params.onEvent(JSON.parse(jsonText) as StreamEventPayload);
      } catch {
        // Ignore incomplete trailing frame
      }
    }
  }
}
