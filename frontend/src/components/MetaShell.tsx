"use client";

import Link from "next/link";
import { ArrowUpRight, ShieldCheck, Terminal } from "lucide-react";
import { getFrontendConfig } from "@/lib/config";
import type { MetaResponse } from "@/lib/types";

interface MetaShellProps {
  meta: MetaResponse | null;
  children: React.ReactNode;
}

export function MetaShell({ meta, children }: MetaShellProps) {
  const cfg = getFrontendConfig();

  return (
    <div className="min-h-screen flex flex-col hero-backdrop">
      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-[#070a12]/80 backdrop-blur-xl">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3.5 sm:px-6 lg:px-8">
          <Link href="/" className="flex items-center gap-3 group">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-cyan-500/30 bg-cyan-500/10 text-cyan-300 transition group-hover:border-cyan-400/60">
              <Terminal className="h-4 w-4" />
            </span>
            <div className="flex flex-col">
              <span className="text-sm font-semibold tracking-tight text-slate-100">
                {meta ? meta.app_name : "Connecting..."}
              </span>
              <span className="text-[11px] font-mono text-slate-400">
                {meta ? `v${meta.app_version}` : cfg.apiUrl}
              </span>
            </div>
          </Link>

          <nav className="flex items-center gap-2 sm:gap-3">
            {meta?.features.demo_mode && (
              <span className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-xs font-medium text-emerald-300">
                <ShieldCheck className="h-3.5 w-3.5" />
                Sandbox Safe
              </span>
            )}
            <Link
              href={cfg.routes.login}
              className="rounded-lg border border-slate-700/80 bg-slate-900/60 px-3.5 py-1.5 text-xs sm:text-sm font-medium text-slate-200 transition hover:border-slate-500 hover:bg-slate-800"
            >
              Sign In
            </Link>
            <Link
              href={cfg.routes.workspace}
              className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-400 px-3.5 py-1.5 text-xs sm:text-sm font-semibold text-slate-950 transition hover:bg-cyan-300"
            >
              Workspace
              <ArrowUpRight className="h-3.5 w-3.5" />
            </Link>
          </nav>
        </div>
      </header>

      <main className="flex-1">{children}</main>

      <footer className="border-t border-slate-800/70 bg-[#060910] py-8">
        <div className="mx-auto flex max-w-7xl flex-col gap-4 px-4 text-xs text-slate-400 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
          <div className="flex flex-wrap items-center gap-3">
            <span className="font-medium text-slate-300">{meta?.app_name ?? "Backend /meta"}</span>
            {meta?.app_version && <span className="font-mono text-slate-500">v{meta.app_version}</span>}
            {meta?.app_tagline && <span className="text-slate-500">• {meta.app_tagline}</span>}
          </div>

          <div className="flex flex-wrap items-center gap-4">
            <Link href={cfg.routes.privacy} className="hover:text-slate-200 transition">
              Privacy Policy
            </Link>
            <Link href={cfg.routes.terms} className="hover:text-slate-200 transition">
              Terms of Service
            </Link>
            {meta?.links.github_url && (
              <a
                href={meta.links.github_url}
                target="_blank"
                rel="noreferrer"
                className="hover:text-slate-200 transition"
              >
                GitHub
              </a>
            )}
            {meta?.links.linkedin_url && (
              <a
                href={meta.links.linkedin_url}
                target="_blank"
                rel="noreferrer"
                className="hover:text-slate-200 transition"
              >
                LinkedIn
              </a>
            )}
            {meta?.links.contact_url && (
              <a
                href={meta.links.contact_url}
                target="_blank"
                rel="noreferrer"
                className="hover:text-slate-200 transition"
              >
                Contact
              </a>
            )}
          </div>
        </div>
      </footer>
    </div>
  );
}
