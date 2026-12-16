"use client";

import React from "react";

interface MarkdownTextProps {
  content: string;
}

const TOKEN_SPLIT_RE =
  /(\[[^\]]+\]\(https?:\/\/[^\s)]+\)|https?:\/\/[^\s<>()]+|`[^`]+`|\*\*[^*]+\*\*|\*[^*\n]+\*)/g;
const MARKDOWN_LINK_RE = /^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/;
const HEADING_RE = /^(#{1,4})\s+(.+)$/;
const UL_RE = /^\s*[-*+]\s+(.+)$/;
const OL_RE = /^\s*\d+[.)]\s+(.+)$/;
const HR_RE = /^\s*(?:[-*_]\s*){3,}$/;
const QUOTE_RE = /^\s*>\s?(.*)$/;
const TABLE_SEP_RE = /^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$/;

type CellAlign = "left" | "center" | "right";

function splitTableCells(line: string): string[] {
  const trimmed = line.trim();
  const stripped = trimmed.replace(/^\|/, "").replace(/\|$/, "");
  return stripped.split("|").map((cell) => cell.trim());
}

function parseAlignments(sepLine: string, colCount: number): CellAlign[] {
  const raw = splitTableCells(sepLine);
  return Array.from({ length: colCount }, (_, idx) => {
    const token = raw[idx] ?? "---";
    const left = token.startsWith(":");
    const right = token.endsWith(":");
    if (left && right) return "center";
    if (right) return "right";
    return "left";
  });
}

function alignClass(align: CellAlign): string {
  if (align === "center") return "text-center";
  if (align === "right") return "text-right";
  return "text-left";
}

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
    if (part.startsWith("*") && part.endsWith("*") && part.length >= 3) {
      return (
        <em key={key} className="italic text-slate-100">
          {part.slice(1, -1)}
        </em>
      );
    }
    return <React.Fragment key={key}>{part}</React.Fragment>;
  });
}

export function MarkdownText({ content }: MarkdownTextProps) {
  const lines = content.replace(/\r\n/g, "\n").split("\n");
  const blocks: React.ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i += 1;
      continue;
    }

    // Fenced code blocks
    if (trimmed.startsWith("```")) {
      const lang = trimmed.slice(3).trim();
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) i += 1;
      blocks.push(
        <div key={`code-${blocks.length}`} className="my-2 overflow-hidden rounded-xl border border-slate-700/80 bg-slate-950/90">
          {lang && (
            <div className="border-b border-slate-800 px-3 py-1 text-[10px] font-mono uppercase tracking-wider text-slate-400">
              {lang}
            </div>
          )}
          <pre className="overflow-x-auto p-3 text-xs font-mono leading-relaxed text-slate-200">
            <code>{codeLines.join("\n")}</code>
          </pre>
        </div>
      );
      continue;
    }

    // Markdown table: header row + separator row + body rows
    if (line.includes("|") && i + 1 < lines.length && TABLE_SEP_RE.test(lines[i + 1])) {
      const headers = splitTableCells(line);
      const alignments = parseAlignments(lines[i + 1], headers.length);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
        const cells = splitTableCells(lines[i]);
        while (cells.length < headers.length) cells.push("");
        rows.push(cells.slice(0, headers.length));
        i += 1;
      }
      blocks.push(
        <div key={`tbl-${blocks.length}`} className="my-2.5 overflow-x-auto rounded-xl border border-slate-700/80 bg-slate-950/60">
          <table className="w-full border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-700/80 bg-slate-900/90">
                {headers.map((h, colIdx) => (
                  <th
                    key={`th-${colIdx}`}
                    className={`px-3 py-2 font-semibold text-slate-100 ${alignClass(alignments[colIdx] ?? "left")}`}
                  >
                    {renderInline(h, `th-${blocks.length}-${colIdx}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {rows.map((row, rowIdx) => (
                <tr key={`tr-${rowIdx}`} className="hover:bg-slate-900/40">
                  {row.map((cell, colIdx) => (
                    <td
                      key={`td-${rowIdx}-${colIdx}`}
                      className={`px-3 py-2 text-slate-300 align-top ${alignClass(alignments[colIdx] ?? "left")}`}
                    >
                      {renderInline(cell, `td-${blocks.length}-${rowIdx}-${colIdx}`)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    // Horizontal rule
    if (HR_RE.test(line)) {
      blocks.push(<hr key={`hr-${blocks.length}`} className="my-3 border-slate-800" />);
      i += 1;
      continue;
    }

    // Headings
    const headingMatch = line.match(HEADING_RE);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const text = headingMatch[2];
      const headingClasses: Record<number, string> = {
        1: "mt-3 mb-1.5 text-base font-bold text-slate-50",
        2: "mt-3 mb-1 text-[15px] font-semibold text-slate-50",
        3: "mt-2.5 mb-1 text-sm font-semibold text-cyan-200",
        4: "mt-2 mb-0.5 text-xs font-semibold uppercase tracking-wide text-slate-300",
      };
      blocks.push(
        <div key={`hd-${blocks.length}`} className={headingClasses[level] ?? headingClasses[3]}>
          {renderInline(text, `hd-${blocks.length}`)}
        </div>
      );
      i += 1;
      continue;
    }

    // Blockquote
    if (QUOTE_RE.test(line)) {
      const quoteLines: string[] = [];
      while (i < lines.length && QUOTE_RE.test(lines[i])) {
        const m = lines[i].match(QUOTE_RE);
        if (m) quoteLines.push(m[1]);
        i += 1;
      }
      blocks.push(
        <blockquote
          key={`qt-${blocks.length}`}
          className="my-2 border-l-2 border-cyan-500/50 pl-3 text-slate-300 space-y-1"
        >
          {quoteLines.map((ql, idx) => (
            <p key={`ql-${idx}`}>{renderInline(ql, `qt-${blocks.length}-${idx}`)}</p>
          ))}
        </blockquote>
      );
      continue;
    }

    // Unordered list
    if (UL_RE.test(line)) {
      const items: string[] = [];
      while (i < lines.length && UL_RE.test(lines[i])) {
        const m = lines[i].match(UL_RE);
        if (m) items.push(m[1]);
        i += 1;
      }
      blocks.push(
        <ul key={`ul-${blocks.length}`} className="my-1.5 list-disc space-y-1 pl-5 text-slate-200">
          {items.map((item, idx) => (
            <li key={`li-${idx}`}>{renderInline(item, `ul-${blocks.length}-${idx}`)}</li>
          ))}
        </ul>
      );
      continue;
    }

    // Ordered list
    if (OL_RE.test(line)) {
      const items: string[] = [];
      while (i < lines.length && OL_RE.test(lines[i])) {
        const m = lines[i].match(OL_RE);
        if (m) items.push(m[1]);
        i += 1;
      }
      blocks.push(
        <ol key={`ol-${blocks.length}`} className="my-1.5 list-decimal space-y-1 pl-5 text-slate-200">
          {items.map((item, idx) => (
            <li key={`li-${idx}`}>{renderInline(item, `ol-${blocks.length}-${idx}`)}</li>
          ))}
        </ol>
      );
      continue;
    }

    // Standard paragraph line
    blocks.push(<p key={`p-${blocks.length}`}>{renderInline(line, `p-${blocks.length}`)}</p>);
    i += 1;
  }

  return <div className="space-y-1.5 text-sm leading-relaxed text-slate-200 break-words">{blocks}</div>;
}
