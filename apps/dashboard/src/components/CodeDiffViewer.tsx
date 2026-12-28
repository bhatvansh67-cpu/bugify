"use client";

import React, { useState } from "react";
import { Check, Copy } from "lucide-react";
import { StatusBadge } from "./StatusBadge";

export interface DiffInput {
  path: string;
  status?: string;
  language?: string;
  patch?: string | null;
  baseline_hash?: string | null;
  current_hash?: string | null;
  baseline_content?: string | null;
  current_content?: string | null;
  additions?: number;
  deletions?: number;
  footer?: React.ReactNode;
}

interface SplitCell {
  num: number | null;
  text: string;
  kind: "ctx" | "del" | "add" | "empty" | "hunk";
}

function buildSplitRows(diff: DiffInput): Array<{ left: SplitCell; right: SplitCell }> {
  if (!diff.patch) {
    const lines = (diff.current_content ?? diff.baseline_content ?? "").split("\n");
    return lines.map((text, idx) => ({
      left: { num: idx + 1, text, kind: "ctx" },
      right: { num: idx + 1, text, kind: "ctx" },
    }));
  }

  const rows: Array<{ left: SplitCell; right: SplitCell }> = [];
  let leftLine = 1;
  let rightLine = 1;
  let pendingDel: SplitCell[] = [];
  let pendingAdd: SplitCell[] = [];

  const flushPending = () => {
    const count = Math.max(pendingDel.length, pendingAdd.length);
    for (let i = 0; i < count; i++) {
      rows.push({
        left: pendingDel[i] ?? { num: null, text: "", kind: "empty" },
        right: pendingAdd[i] ?? { num: null, text: "", kind: "empty" },
      });
    }
    pendingDel = [];
    pendingAdd = [];
  };

  for (const line of diff.patch.split("\n")) {
    if (line.startsWith("---") || line.startsWith("+++")) continue;
    if (line.startsWith("@@")) {
      flushPending();
      const match = /@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(line);
      if (match) {
        leftLine = Number(match[1]);
        rightLine = Number(match[2]);
      }
      rows.push({
        left: { num: null, text: line, kind: "hunk" },
        right: { num: null, text: "", kind: "hunk" },
      });
    } else if (line.startsWith("-")) {
      pendingDel.push({ num: leftLine++, text: line.slice(1), kind: "del" });
    } else if (line.startsWith("+")) {
      pendingAdd.push({ num: rightLine++, text: line.slice(1), kind: "add" });
    } else {
      flushPending();
      const text = line.startsWith(" ") ? line.slice(1) : line;
      rows.push({
        left: { num: leftLine++, text, kind: "ctx" },
        right: { num: rightLine++, text, kind: "ctx" },
      });
    }
  }
  flushPending();
  return rows;
}

function splitCellClass(kind: SplitCell["kind"]): string {
  if (kind === "del") return "bg-diff-del-bg text-diff-del-fg";
  if (kind === "add") return "bg-diff-add-bg text-diff-add-fg";
  if (kind === "hunk") return "bg-diff-hunk-bg text-fg-muted";
  if (kind === "empty") return "bg-surface-subtle text-fg-muted";
  return "text-fg-secondary";
}

export function CodeDiffViewer({ diff }: { diff: DiffInput }) {
  const canSplit =
    diff.baseline_content !== undefined &&
    diff.baseline_content !== null &&
    diff.current_content !== undefined &&
    diff.current_content !== null;
  const [viewMode, setViewMode] = useState<"unified" | "side-by-side">(canSplit ? "side-by-side" : "unified");
  const [copied, setCopied] = useState(false);

  const copyPath = async () => {
    await navigator.clipboard?.writeText(diff.path);
    setCopied(true);
    setTimeout(() => setCopied(false), 1400);
  };

  return (
    <section
      aria-label={`Diff for ${diff.path}`}
      className="overflow-hidden rounded-md border border-border bg-surface"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-surface-subtle px-3 py-2">
        <div className="flex min-w-0 items-center gap-2">
          <span className="truncate font-mono text-[12px] font-medium text-fg">{diff.path}</span>
          <button
            type="button"
            onClick={() => void copyPath()}
            aria-label={`Copy path ${diff.path}`}
            className="rounded p-0.5 text-fg-muted transition-colors hover:bg-surface-hover hover:text-fg"
          >
            {copied ? <Check className="h-3 w-3 text-success" aria-hidden="true" /> : <Copy className="h-3 w-3" aria-hidden="true" />}
          </button>
          {diff.status ? <StatusBadge status={diff.status} /> : null}
        </div>
        <div className="flex items-center gap-2.5 text-[11px]">
          {diff.language ? <span className="font-mono text-fg-muted">{diff.language}</span> : null}
          {typeof diff.additions === "number" ? (
            <span className="tabular-nums font-mono text-success">+{diff.additions}</span>
          ) : null}
          {typeof diff.deletions === "number" ? (
            <span className="tabular-nums font-mono text-danger">-{diff.deletions}</span>
          ) : null}
          {canSplit ? (
            <div role="group" aria-label="Diff view mode" className="inline-flex overflow-hidden rounded border border-border bg-surface">
              <button
                type="button"
                aria-pressed={viewMode === "unified"}
                onClick={() => setViewMode("unified")}
                className={`px-2 py-0.5 font-medium transition-colors ${
                  viewMode === "unified" ? "bg-surface-hover text-fg" : "text-fg-muted hover:text-fg"
                }`}
              >
                Unified
              </button>
              <button
                type="button"
                aria-pressed={viewMode === "side-by-side"}
                onClick={() => setViewMode("side-by-side")}
                className={`border-l border-border px-2 py-0.5 font-medium transition-colors ${
                  viewMode === "side-by-side" ? "bg-surface-hover text-fg" : "text-fg-muted hover:text-fg"
                }`}
              >
                Split
              </button>
            </div>
          ) : null}
        </div>
      </div>

      {viewMode === "side-by-side" && canSplit ? (
        <div className="dev-scroll overflow-x-auto">
          <div className="min-w-[680px] font-mono text-[12px] leading-[20px]">
            <div className="grid grid-cols-2 divide-x divide-border border-b border-border bg-diff-hunk-bg text-[11px] text-fg-muted">
              <div className="px-3 py-1">Baseline{diff.baseline_hash ? ` · ${diff.baseline_hash}` : ""}</div>
              <div className="px-3 py-1">Current{diff.current_hash ? ` · ${diff.current_hash}` : ""}</div>
            </div>
            {buildSplitRows(diff).map((row, idx) => (
              <div key={idx} className="grid grid-cols-2 divide-x divide-border">
                <div className={`flex px-2 ${splitCellClass(row.left.kind)}`}>
                  <span className="tabular-nums mr-2 w-7 shrink-0 select-none text-right text-[11px] opacity-45">
                    {row.left.num ?? ""}
                  </span>
                  <span className="mr-1.5 w-3 shrink-0 select-none opacity-60">
                    {row.left.kind === "del" ? "-" : " "}
                  </span>
                  <span className="whitespace-pre">{row.left.text || " "}</span>
                </div>
                <div className={`flex px-2 ${splitCellClass(row.right.kind)}`}>
                  <span className="tabular-nums mr-2 w-7 shrink-0 select-none text-right text-[11px] opacity-45">
                    {row.right.num ?? ""}
                  </span>
                  <span className="mr-1.5 w-3 shrink-0 select-none opacity-60">
                    {row.right.kind === "add" ? "+" : " "}
                  </span>
                  <span className="whitespace-pre">{row.right.text || " "}</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : diff.patch ? (
        <pre className="dev-scroll overflow-x-auto font-mono text-[12px] leading-[20px]">
          {diff.patch.split("\n").map((line, i) => {
            const isAdd = line.startsWith("+") && !line.startsWith("+++");
            const isDel = line.startsWith("-") && !line.startsWith("---");
            const isHunk = line.startsWith("@@") || line.startsWith("---") || line.startsWith("+++");
            const cls = isAdd
              ? "bg-diff-add-bg text-diff-add-fg"
              : isDel
              ? "bg-diff-del-bg text-diff-del-fg"
              : isHunk
              ? "bg-diff-hunk-bg text-fg-muted"
              : "text-fg-secondary";
            return (
              <div key={i} className={`flex px-3 ${cls}`}>
                <span className="tabular-nums mr-3 inline-block w-7 shrink-0 select-none text-right text-[11px] opacity-45">
                  {i + 1}
                </span>
                <span className="whitespace-pre">{line || " "}</span>
              </div>
            );
          })}
        </pre>
      ) : (
        <p className="px-3 py-2.5 font-mono text-[12px] text-fg-muted">
          No diff patch stored for this file revision.
        </p>
      )}

      {diff.footer ? (
        <div className="border-t border-border bg-surface-subtle px-3 py-2 text-[12px] text-fg-muted">{diff.footer}</div>
      ) : null}
    </section>
  );
}
