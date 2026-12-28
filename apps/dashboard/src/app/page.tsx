"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, GitCommitHorizontal, RefreshCw } from "lucide-react";
import { api, formatRelativeTime } from "@/lib/api";
import type { CommitSummary, Comparison, Finding } from "@/lib/types";
import { useRepo } from "@/components/RepoContext";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { EmptyState, ErrorState, LoadingMetricStrip, LoadingRows, PartialBanner } from "@/components/States";

export default function OverviewPage() {
  const { selectedRepo, selectedBranch, loading: repoLoading, error: repoError, refreshRepositories } = useRepo();
  const [commits, setCommits] = useState<CommitSummary[]>([]);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [openTotal, setOpenTotal] = useState(0);
  const [regressions, setRegressions] = useState<Comparison[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!selectedRepo) return;
    setLoading(true);
    setError(null);
    try {
      const [c, f, r] = await Promise.all([
        api.listCommits(selectedRepo.id, { branch: selectedBranch || undefined, page_size: 6 }),
        api.listFindings(selectedRepo.id, { branch: selectedBranch || undefined, review_status: "open" }),
        api.listRegressions(selectedRepo.id),
      ]);
      setCommits(c.items);
      setOpenTotal(f.total);
      setFindings(f.items.slice(0, 6));
      setRegressions(r.filter((x) => x.result_summary.regressions > 0 || x.result_summary.uncertain).slice(0, 4));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load overview.");
    } finally {
      setLoading(false);
    }
  }, [selectedRepo, selectedBranch]);

  useEffect(() => {
    void load();
  }, [load]);

  if (repoLoading) {
    return (
      <div className="space-y-6">
        <LoadingMetricStrip />
        <LoadingRows count={4} />
      </div>
    );
  }
  if (repoError) return <ErrorState message={repoError} onRetry={() => void refreshRepositories()} />;
  if (!selectedRepo) {
    return (
      <EmptyState
        title="No repository connected"
        description="Connect a GitHub repository in Settings to begin monitoring commits, static findings, and test regressions."
        action={
          <Link
            href="/settings"
            className="inline-flex items-center gap-1.5 rounded-md bg-fg px-3 py-1.5 text-[13px] font-medium text-bg transition-opacity hover:opacity-90"
          >
            Connect repository
          </Link>
        }
      />
    );
  }

  const latest = selectedRepo.latest_analysis;
  const regCount = regressions.reduce((acc, r) => acc + (r.result_summary.regressions || 0), 0);

  return (
    <div className="space-y-6">
      <PageHeader
        title={selectedRepo.full_name}
        meta={
          <>
            <span>
              Branch <span className="font-mono text-fg">{selectedBranch || "all"}</span>
            </span>
            <span aria-hidden="true">·</span>
            <span>
              {selectedRepo.last_synced_at
                ? `Last synced ${formatRelativeTime(selectedRepo.last_synced_at)}`
                : "Never synced"}
            </span>
          </>
        }
        actions={
          <>
            <Link
              href="/compare"
              className="inline-flex items-center rounded-md border border-border bg-surface px-3 py-1.5 text-[12px] font-medium text-fg transition-colors hover:border-border-strong hover:bg-surface-hover"
            >
              Compare commits
            </Link>
            <button
              type="button"
              onClick={() => void load()}
              className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-3 py-1.5 text-[12px] font-medium text-fg transition-colors hover:border-border-strong hover:bg-surface-hover"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
              Refresh
            </button>
          </>
        }
      />

      {error ? <ErrorState message={error} onRetry={() => void load()} /> : null}

      {/* Hairline summary strip — every figure links directly to underlying evidence */}
      <div className="grid grid-cols-2 divide-x divide-y divide-border overflow-hidden rounded-md border border-border bg-surface md:grid-cols-4 md:divide-y-0">
        <div className="p-4">
          <p className="text-[11px] font-medium uppercase tracking-[0.04em] text-fg-muted">Latest analysis</p>
          <div className="mt-2 flex items-center gap-2">
            {latest ? <StatusBadge status={latest.status} /> : <span className="text-[13px] text-fg-muted">Pending</span>}
          </div>
          {latest?.analyzer_version ? (
            <p className="mt-2 truncate font-mono text-[11px] text-fg-muted">{latest.analyzer_version}</p>
          ) : null}
        </div>
        <Link href="/findings" className="group block p-4 transition-colors hover:bg-surface-subtle">
          <p className="text-[11px] font-medium uppercase tracking-[0.04em] text-fg-muted">Open findings</p>
          <p className="tabular-nums mt-1.5 text-[24px] font-semibold leading-none tracking-[-0.02em] text-fg">
            {openTotal}
          </p>
          <p className="mt-2 inline-flex items-center gap-1 text-[11px] text-fg-muted group-hover:text-fg">
            Review findings <ArrowRight className="h-3 w-3" aria-hidden="true" />
          </p>
        </Link>
        <Link href="/regressions" className="group block p-4 transition-colors hover:bg-surface-subtle">
          <p className="text-[11px] font-medium uppercase tracking-[0.04em] text-fg-muted">Test regressions</p>
          <p
            className={`tabular-nums mt-1.5 text-[24px] font-semibold leading-none tracking-[-0.02em] ${
              regCount > 0 ? "text-danger" : "text-fg"
            }`}
          >
            {regCount}
          </p>
          <p className="mt-2 inline-flex items-center gap-1 text-[11px] text-fg-muted group-hover:text-fg">
            Inspect comparisons <ArrowRight className="h-3 w-3" aria-hidden="true" />
          </p>
        </Link>
        <Link href="/settings" className="group block p-4 transition-colors hover:bg-surface-subtle">
          <p className="text-[11px] font-medium uppercase tracking-[0.04em] text-fg-muted">Monitored branches</p>
          <p className="tabular-nums mt-1.5 text-[24px] font-semibold leading-none tracking-[-0.02em] text-fg">
            {selectedRepo.branches.filter((b) => b.monitoring_enabled).length}
          </p>
          <p className="mt-2 text-[11px] text-fg-muted">
            of {selectedRepo.branch_count} total
          </p>
        </Link>
      </div>

      {latest?.status === "partial" ? <PartialBanner title="Partial analysis" notes={latest.partial_notes} /> : null}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Commit Timeline */}
        <section aria-labelledby="recent-commits-heading" className="space-y-3 lg:col-span-6">
          <div className="flex items-center justify-between">
            <h2 id="recent-commits-heading" className="text-[14px] font-semibold tracking-[-0.01em] text-fg">
              Commit timeline
            </h2>
            <Link href="/commits" className="inline-flex items-center gap-1 text-[12px] text-accent hover:underline">
              All commits <ArrowRight className="h-3 w-3" aria-hidden="true" />
            </Link>
          </div>
          {loading ? (
            <LoadingRows count={4} />
          ) : commits.length === 0 ? (
            <EmptyState
              title="No commits ingested"
              description="Push to a monitored branch or run scripts/seed.py to populate local development fixtures."
            />
          ) : (
            <ol className="relative divide-y divide-border overflow-hidden rounded-md border border-border bg-surface">
              {commits.map((c, idx) => (
                <li key={c.id} className="relative">
                  <Link
                    href={`/commits/${c.id}`}
                    className="flex items-start justify-between gap-3 px-4 py-3 transition-colors hover:bg-surface-subtle"
                  >
                    <div className="relative flex min-w-0 items-start gap-3">
                      <div className="relative flex shrink-0 flex-col items-center pt-0.5">
                        <span className="flex h-5 w-5 items-center justify-center rounded-full border border-border bg-surface-subtle text-fg-muted">
                          <GitCommitHorizontal className="h-3 w-3" aria-hidden="true" />
                        </span>
                        {idx < commits.length - 1 ? (
                          <span className="mt-1 h-5 w-px bg-border" aria-hidden="true" />
                        ) : null}
                      </div>
                      <div className="min-w-0">
                        <p className="truncate text-[13px] font-medium text-fg">{c.message.split("\n")[0]}</p>
                        <p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[12px] text-fg-muted">
                          <span className="rounded border border-border bg-surface-subtle px-1 py-0 font-mono text-[11px] text-fg-secondary">
                            {c.short_sha}
                          </span>
                          <span>{c.author_name}</span>
                          <span aria-hidden="true">·</span>
                          <span>{formatRelativeTime(c.committed_at)}</span>
                        </p>
                      </div>
                    </div>
                    {c.latest_analysis ? (
                      <StatusBadge status={c.latest_analysis.status} />
                    ) : (
                      <StatusBadge status="queued" labelOverride="Pending" />
                    )}
                  </Link>
                </li>
              ))}
            </ol>
          )}
        </section>

        {/* Open Findings */}
        <section aria-labelledby="open-findings-heading" className="space-y-3 lg:col-span-6">
          <div className="flex items-center justify-between">
            <h2 id="open-findings-heading" className="text-[14px] font-semibold tracking-[-0.01em] text-fg">
              Open findings
            </h2>
            <Link href="/findings" className="inline-flex items-center gap-1 text-[12px] text-accent hover:underline">
              Manage findings <ArrowRight className="h-3 w-3" aria-hidden="true" />
            </Link>
          </div>
          {loading ? (
            <LoadingRows count={4} />
          ) : findings.length === 0 ? (
            <EmptyState
              title="No open findings"
              description="All findings for the selected scope have been reviewed or the analyzer reported none."
            />
          ) : (
            <div className="divide-y divide-border overflow-hidden rounded-md border border-border bg-surface">
              {findings.map((f) => (
                <Link
                  key={f.id}
                  href={`/findings?selected=${f.id}`}
                  className="flex items-start justify-between gap-3 px-4 py-3 transition-colors hover:bg-surface-subtle"
                >
                  <div className="min-w-0">
                    <p className="truncate text-[13px] font-medium text-fg">{f.title}</p>
                    <p className="mt-0.5 truncate font-mono text-[11px] text-fg-muted">
                      {f.file_path}:{f.start_line} · {f.rule_id}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <StatusBadge status={f.priority} />
                    <StatusBadge status={f.evidence_basis} />
                  </div>
                </Link>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
