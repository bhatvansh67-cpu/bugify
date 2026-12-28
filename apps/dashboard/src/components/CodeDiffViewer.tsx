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
          <div className="grid min-w-[680px] grid-cols-2 divide-x divide-border font-mono text-[12px] leading-[20px]">
            {(() => {
              const left = (diff.baseline_content || "").split("\n");
              const right = (diff.current_content || "").split("\n");
              const maxLen = Math.max(left.length, right.length);
              return (
                <>
                  <div>
                    <div className="border-b border-border bg-diff-hunk-bg px-3 py-1 text-[11px] text-fg-muted">
                      Baseline{diff.baseline_hash ? ` · ${diff.baseline_hash}` : ""}
                    </div>
                    {Array.from({ length: maxLen }).map((_, i) => {
                      const l = left[i] ?? "";
                      const r = right[i] ?? "";
                      const isDel = l !== r && l !== "";
                      return (
                        <div key={i} className={`flex px-2 ${isDel ? "bg-diff-del-bg text-diff-del-fg" : "text-fg-secondary"}`}>
                          <span className="tabular-nums mr-2 w-7 shrink-0 select-none text-right text-[11px] opacity-45">
                            {i + 1}
                          </span>
                          <span className="mr-1.5 w-3 shrink-0 select-none opacity-60">{isDel ? "-" : " "}</span>
                          <span className="whitespace-pre">{l || " "}</span>
                        </div>
                      );
                    })}
                  </div>
                  <div>
                    <div className="border-b border-border bg-diff-hunk-bg px-3 py-1 text-[11px] text-fg-muted">
                      Current{diff.current_hash ? ` · ${diff.current_hash}` : ""}
                    </div>
                    {Array.from({ length: maxLen }).map((_, i) => {
                      const l = left[i] ?? "";
                      const r = right[i] ?? "";
                      const isAdd = l !== r && r !== "";
                      return (
                        <div key={i} className={`flex px-2 ${isAdd ? "bg-diff-add-bg text-diff-add-fg" : "text-fg-secondary"}`}>
                          <span className="tabular-nums mr-2 w-7 shrink-0 select-none text-right text-[11px] opacity-45">
                            {i + 1}
                          </span>
                          <span className="mr-1.5 w-3 shrink-0 select-none opacity-60">{isAdd ? "+" : " "}</span>
                          <span className="whitespace-pre">{r || " "}</span>
                        </div>
                      );
                    })}
                  </div>
                </>
              );
            })()}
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
