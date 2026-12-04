"use client";

import React from "react";

interface MarkdownTextProps {
  content: string;
}

const TOKEN_SPLIT_RE = /(\[[^\]]+\]\(https?:\/\/[^\s)]+\)|https?:\/\/[^\s<>()]+|`[^`]+`|\*\*[^*]+\*\*)/g;
const MARKDOWN_LINK_RE = /^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/;

function renderInline(line: string, keyPrefix: string): React.ReactNode[] {
  const parts = line.split(TOKEN_SPLIT_RE);
  return parts.map((part, idx) => {
    const key = `${keyPrefix}-${idx}`;
    const mdLink = part.match(MARKDOWN_LINK_RE);
    if (mdLink) {
      return (
        <a
          key={key}
          href={mdLink[2]}
          target="_blank"
          rel="noreferrer"
          className="text-cyan-300 underline decoration-cyan-500/40 hover:text-cyan-200 break-all"
        >
          {mdLink[1]}
        </a>
      );
    }
    if (part.startsWith("http://") || part.startsWith("https://")) {
      return (
        <a
          key={key}
          href={part}
          target="_blank"
          rel="noreferrer"
          className="text-cyan-300 underline decoration-cyan-500/40 hover:text-cyan-200 break-all"
        >
          {part}
        </a>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
      return (
        <code
          key={key}
          className="rounded bg-slate-800/90 px-1.5 py-0.5 font-mono text-[12px] text-cyan-200"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    if (part.startsWith("**") && part.endsWith("**") && part.length >= 4) {
      return (
        <strong key={key} className="font-semibold text-slate-50">
          {part.slice(2, -2)}
        </strong>
      );
    }
    return <React.Fragment key={key}>{part}</React.Fragment>;
  });
}

export function MarkdownText({ content }: MarkdownTextProps) {
  const lines = content.split("\n");
  return (
    <div className="space-y-1.5 text-sm leading-relaxed text-slate-200 break-words">
      {lines.map((line, i) => {
        if (!line.trim()) {
          return <div key={`sp-${i}`} className="h-1.5" />;
        }
        return <p key={`ln-${i}`}>{renderInline(line, `ln-${i}`)}</p>;
      })}
    </div>
  );
}
