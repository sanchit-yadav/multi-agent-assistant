import { getFrontendConfig, getServerApiUrl } from "@/lib/config";
import type { HealthResponse, MetaResponse } from "@/lib/types";

export interface MetaLoadResult {
  meta: MetaResponse | null;
  error: string | null;
}

export async function fetchMeta(): Promise<MetaLoadResult> {
  const cfg = getFrontendConfig();
  const baseUrl = getServerApiUrl();
  try {
    const res = await fetch(`${baseUrl}/meta`, {
      next: { revalidate: cfg.metaRevalidateSeconds },
      signal: AbortSignal.timeout(cfg.timeouts.requestMs),
    });
    if (!res.ok) {
      return {
        meta: null,
        error: `Backend /meta returned HTTP ${res.status}.`,
      };
    }
    const meta = (await res.json()) as MetaResponse;
    return { meta, error: null };
  } catch (err) {
    const msg = err instanceof Error ? err.message : "Failed to load /meta from backend.";
    return { meta: null, error: msg };
  }
}

export async function fetchHealth(): Promise<HealthResponse | null> {
  const cfg = getFrontendConfig();
  const baseUrl = getServerApiUrl();
  try {
    const res = await fetch(`${baseUrl}/health`, {
      cache: "no-store",
      signal: AbortSignal.timeout(cfg.timeouts.requestMs),
    });
    if (!res.ok) return null;
    return (await res.json()) as HealthResponse;
  } catch {
    return null;
  }
}
