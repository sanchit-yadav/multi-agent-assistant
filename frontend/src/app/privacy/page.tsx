import Link from "next/link";
import { MetaShell } from "@/components/MetaShell";
import { fetchMeta } from "@/lib/meta";

export const dynamic = "force-dynamic";

export default async function PrivacyPage() {
  const { meta } = await fetchMeta();

  return (
    <MetaShell meta={meta}>
      <article className="mx-auto max-w-3xl px-4 py-12 sm:px-6 lg:px-8 space-y-6 text-sm leading-relaxed text-slate-300">
        <div className="space-y-2 border-b border-slate-800 pb-6">
          <h1 className="text-3xl font-bold text-slate-50">Privacy Policy</h1>
          <p className="text-xs text-slate-400">
            Data handling summary for {meta?.app_name ?? "this deployment"} matching our backend stores and retention controls.
          </p>
        </div>

        <section className="space-y-2">
          <h2 className="text-lg font-semibold text-slate-100">1. Data Stored Per User</h2>
          <p>
            Every record is strictly isolated by your <code className="font-mono text-cyan-300">user_id</code> (verified Supabase UUID or ephemeral guest demo ID):
          </p>
          <ul className="list-disc pl-5 space-y-1 text-slate-400">
            <li><strong>PostgreSQL / SQLite:</strong> Chat sessions, message transcripts, pending approval drafts, usage/cost telemetry, action/error audit logs (with request ID and masked client IP), and temporary idempotency records.</li>
            <li><strong>Redis:</strong> Hot conversation turn cache, map lookup cache, rate-limit counters, daily spending quotas, and active SSE stream slots.</li>
            <li><strong>Qdrant:</strong> Semantic conversation memory embeddings filtered strictly by <code className="font-mono">user_id</code> and <code className="font-mono">session_id</code>.</li>
          </ul>
        </section>

        <section className="space-y-2">
          <h2 className="text-lg font-semibold text-slate-100">2. Third-Party Services</h2>
          <p className="text-slate-400">
            Prompts and tool actions may be processed by Supabase Auth, Groq, Google Gemini, Tavily, DuckDuckGo, OpenStreetMap (Nominatim/Overpass), optional Langfuse/LangSmith telemetry (with PII redaction), and owner-only Gmail/Calendar integrations. Public demo visitors never trigger live external email or calendar writes.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="text-lg font-semibold text-slate-100">3. Export, Retention & Account Deletion</h2>
          <p className="text-slate-400">
            You can export all your persisted account data as JSON via <code className="font-mono">GET /account/export</code> or permanently delete all messages, sessions, vectors, logs, and auth records via <code className="font-mono">DELETE /account</code> inside the workspace Account tab. Automated retention jobs purge stale logs, expired idempotency keys, and inactive threads.
          </p>
        </section>

        <div className="pt-4">
          <Link href="/" className="text-cyan-300 hover:text-cyan-200 font-medium">
            ← Return Home
          </Link>
        </div>
      </article>
    </MetaShell>
  );
}
