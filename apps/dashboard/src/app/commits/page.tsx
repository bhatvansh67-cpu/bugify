"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Check, Copy, Search } from "lucide-react";
import { api, formatRelativeTime } from "@/lib/api";
import type { CommitSummary } from "@/lib/types";
import { useRepo } from "@/components/RepoContext";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { EmptyState, ErrorState, LoadingRows } from "@/components/States";

export default function CommitsPage() {
  const { selectedRepo, selectedBranch } = useRepo();
  const [commits, setCommits] = useState<CommitSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [query, setQuery] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pageSize = 20;

  const load = useCallback(async () => {
    if (!selectedRepo) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.listCommits(selectedRepo.id, {
        branch: selectedBranch || undefined,
        q: query.trim() || undefined,
        page,
        page_size: pageSize,
      });
      setCommits(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load commits.");
    } finally {
      setLoading(false);
    }
  }, [selectedRepo, selectedBranch, query, page]);

  useEffect(() => {
    void load();
  }, [load]);

  const copySha = async (e: React.MouseEvent, id: string, sha: string) => {
    e.preventDefault();
    e.stopPropagation();
    await navigator.clipboard?.writeText(sha);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 1500);
  };

  if (!selectedRepo) {
    return <EmptyState title="Select a repository" description="Connect a repository in Settings to inspect commit history." />;
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Commits"
        description={
          <>
            <span className="tabular-nums font-medium text-fg">{total}</span> commit{total === 1 ? "" : "s"} on{" "}
            <span className="font-mono text-fg">{selectedBranch || "all branches"}</span>
          </>
        }
        actions={
          <div className="relative w-full sm:w-72">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-fg-muted" aria-hidden="true" />
            <input
              type="search"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setPage(1);
              }}
              placeholder="Search message, SHA, author…"
              aria-label="Search commits"
              className="w-full rounded-md border border-border bg-surface py-1.5 pl-8 pr-3 text-[12px] text-fg placeholder:text-fg-muted transition-colors hover:border-border-strong"
            />
          </div>
        }
      />

      {error ? <ErrorState message={error} onRetry={() => void load()} /> : null}

      {loading ? (
        <LoadingRows count={6} />
      ) : commits.length === 0 ? (
        <EmptyState title="No matching commits" description="Try clearing the search query or switching branches." />
      ) : (
        <div className="dev-scroll overflow-x-auto rounded-md border border-border bg-surface">
          <table className="w-full border-collapse text-left text-[13px]">
            <thead className="border-b border-border bg-surface-subtle text-[11px] font-medium uppercase tracking-[0.04em] text-fg-muted">
              <tr>
                <th className="px-4 py-2.5">Commit</th>
                <th className="px-4 py-2.5">SHA</th>
                <th className="px-4 py-2.5">Author</th>
                <th className="px-4 py-2.5 text-right">Files</th>
                <th className="px-4 py-2.5">Time</th>
                <th className="px-4 py-2.5 text-right">Analysis</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {commits.map((c) => (
                <tr key={c.id} className="transition-colors hover:bg-surface-subtle">
                  <td className="max-w-md px-4 py-2.5">
                    <Link href={`/commits/${c.id}`} className="font-medium text-fg hover:text-accent hover:underline">
                      {c.message.split("\n")[0]}
                    </Link>
                  </td>
                  <td className="whitespace-nowrap px-4 py-2.5">
                    <div className="inline-flex items-center gap-1.5 font-mono text-[12px] text-fg-secondary">
                      <span className="rounded border border-border bg-surface-subtle px-1.5 py-0.5 text-[11px]">
                        {c.short_sha}
                      </span>
                      <button
                        type="button"
                        onClick={(e) => void copySha(e, c.id, c.sha)}
                        aria-label={`Copy full SHA for ${c.short_sha}`}
                        className="rounded p-1 text-fg-muted transition-colors hover:bg-surface-hover hover:text-fg"
                      >
                        {copiedId === c.id ? (
                          <Check className="h-3 w-3 text-success" aria-hidden="true" />
                        ) : (
                          <Copy className="h-3 w-3" aria-hidden="true" />
                        )}
                      </button>
                    </div>
                  </td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-[12px] text-fg-muted">{c.author_name}</td>
                  <td className="tabular-nums px-4 py-2.5 text-right font-mono text-[12px] text-fg-muted">
                    {c.changed_files_count}
                  </td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-[12px] text-fg-muted">
                    {formatRelativeTime(c.committed_at)}
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    {c.latest_analysis ? (
                      <StatusBadge status={c.latest_analysis.status} />
                    ) : (
                      <StatusBadge status="queued" labelOverride="Pending" />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {total > pageSize ? (
        <div className="flex items-center justify-between text-[12px] text-fg-muted">
          <span className="tabular-nums">
            Page {page} of {Math.ceil(total / pageSize)}
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => p - 1)}
              className="rounded-md border border-border bg-surface px-2.5 py-1 transition-colors hover:bg-surface-hover disabled:opacity-40"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={page * pageSize >= total}
              onClick={() => setPage((p) => p + 1)}
              className="rounded-md border border-border bg-surface px-2.5 py-1 transition-colors hover:bg-surface-hover disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
