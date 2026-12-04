import Link from "next/link";
import { MetaShell } from "@/components/MetaShell";
import { fetchMeta } from "@/lib/meta";

export const dynamic = "force-dynamic";

export default async function TermsPage() {
  const { meta } = await fetchMeta();

  return (
    <MetaShell meta={meta}>
      <article className="mx-auto max-w-3xl px-4 py-12 sm:px-6 lg:px-8 space-y-6 text-sm leading-relaxed text-slate-300">
        <div className="space-y-2 border-b border-slate-800 pb-6">
          <h1 className="text-3xl font-bold text-slate-50">Terms of Service</h1>
          <p className="text-xs text-slate-400">
            Usage guidelines and execution safety terms for {meta?.app_name ?? "this deployment"}.
          </p>
        </div>

        <section className="space-y-2">
          <h2 className="text-lg font-semibold text-slate-100">1. Demo Mode vs Owner-Only Live Tools</h2>
          <p className="text-slate-400">
            Public visitors, guest demos, and non-owner accounts execute write actions exclusively in simulated <code className="font-mono">[DEMO]</code> mode behind human-in-the-loop approval gates. Real Gmail and Google Calendar integrations operate strictly for the configured owner account.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="text-lg font-semibold text-slate-100">2. Quotas & Acceptable Use</h2>
          <p className="text-slate-400">
            Requests are governed by per-user and per-IP rate limits, daily LLM/token/search/embedding spending caps, concurrent SSE stream limits, and optional recipient domain allowlists. Automated abuse or attempts to bypass tenant isolation are prohibited.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="text-lg font-semibold text-slate-100">3. AI Outputs & Liability</h2>
          <p className="text-slate-400">
            Model responses and external search citations are provided &quot;AS IS&quot; without warranty. Verify critical facts, email recipients, and schedules prior to confirming approvals.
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
