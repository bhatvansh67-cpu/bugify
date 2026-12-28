"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import type { ReportData } from "@/lib/types";
import { useRepo } from "@/components/RepoContext";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { EmptyState, ErrorState, LoadingMetricStrip, LoadingRows } from "@/components/States";

export default function ReportsPage() {
  const { selectedRepo, selectedBranch } = useRepo();
  const [report, setReport] = useState<ReportData | null>(null);
  const [contributor, setContributor] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!selectedRepo) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.getReport(selectedRepo.id, {
        branch: selectedBranch || undefined,
        contributor: contributor.trim() || undefined,
      });
      setReport(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load report.");
    } finally {
      setLoading(false);
    }
  }, [selectedRepo, selectedBranch, contributor]);

  useEffect(() => {
    void load();
  }, [load]);

  if (!selectedRepo) {
    return <EmptyState title="Select a repository" description="Connect a repository in Settings to generate reports." />;
  }

  const maxTrend = Math.max(1, ...(report?.quality_trends.map((t) => t.findings) || [1]));

  return (
    <div className="space-y-6">
      <PageHeader
        title="Reports"
        description="Evidence-linked quality summaries and recurring patterns. No individual developer rankings are computed."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <input
              id="contributor-filter"
              type="text"
              aria-label="Filter by contributor author name"
              value={contributor}
              onChange={(e) => setContributor(e.target.value)}
              placeholder="Filter by author…"
              className="w-48 rounded-md border border-border bg-surface px-2.5 py-1.5 text-[12px] text-fg placeholder:text-fg-muted transition-colors hover:border-border-strong"
            />
            <button
              type="button"
              onClick={() => void load()}
              className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-3 py-1.5 text-[12px] font-medium text-fg transition-colors hover:border-border-strong hover:bg-surface-hover"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
              Refresh
            </button>
          </div>
        }
      />

      {error ? <ErrorState message={error} onRetry={() => void load()} /> : null}

      {loading ? (
        <div className="space-y-5">
          <LoadingMetricStrip />
          <LoadingRows count={4} />
        </div>
      ) : !report ? (
        <EmptyState title="No report data" description="No commits match the selected filters." />
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-2 divide-x divide-y divide-border overflow-hidden rounded-md border border-border bg-surface md:grid-cols-4 md:divide-y-0">
            <div className="p-4">
              <p className="text-[11px] font-medium uppercase tracking-[0.04em] text-fg-muted">Commits</p>
              <p className="tabular-nums mt-1.5 text-[24px] font-semibold leading-none tracking-[-0.02em] text-fg">
                {report.total_commits}
              </p>
            </div>
            <div className="p-4">
              <p className="text-[11px] font-medium uppercase tracking-[0.04em] text-fg-muted">Completed analyses</p>
              <p className="tabular-nums mt-1.5 text-[24px] font-semibold leading-none tracking-[-0.02em] text-fg">
                {report.completed_analyses}
              </p>
            </div>
            <div className="p-4">
              <p className="text-[11px] font-medium uppercase tracking-[0.04em] text-fg-muted">Partial / failed</p>
              <p className="tabular-nums mt-1.5 text-[24px] font-semibold leading-none tracking-[-0.02em] text-fg">
                {report.partial_analyses + report.failed_analyses}
              </p>
            </div>
            <div className="p-4">
              <p className="text-[11px] font-medium uppercase tracking-[0.04em] text-fg-muted">Findings delta</p>
              <p className="tabular-nums mt-1.5 text-[24px] font-semibold leading-none tracking-[-0.02em] text-fg">
                {report.metric_deltas.findings_delta_measured === null
                  ? "—"
                  : report.metric_deltas.findings_delta_measured > 0
                  ? `+${report.metric_deltas.findings_delta_measured}`
                  : report.metric_deltas.findings_delta_measured}
              </p>
              <p className="mt-1.5 text-[11px] text-fg-muted">{report.metric_deltas.basis.replaceAll("_", " ")}</p>
            </div>
          </div>

          {report.quality_trends.length >= 2 ? (
            <section aria-labelledby="trend-heading" className="rounded-md border border-border bg-surface p-4">
              <div className="flex items-baseline justify-between gap-2">
                <h2 id="trend-heading" className="text-[14px] font-semibold text-fg">Findings per day</h2>
                <span className="text-[11px] text-fg-muted">Latest analysis per commit</span>
              </div>
              <div className="mt-4 flex h-36 items-end gap-4 border-b border-border pb-2">
                {report.quality_trends.map((pt) => (
                  <div key={pt.date} className="flex flex-1 flex-col items-center gap-1.5">
                    <span className="tabular-nums font-mono text-[11px] font-medium text-fg-secondary">
                      {pt.findings}
                    </span>
                    <div
                      className="w-full max-w-[44px] rounded-t-[3px] bg-fg/85 transition-opacity hover:bg-accent"
                      style={{ height: `${Math.max(4, Math.round((pt.findings / maxTrend) * 88))}px` }}
                      role="img"
                      aria-label={`${pt.date}: ${pt.findings} finding(s) across ${pt.commits} commit(s)`}
                      title={`${pt.date}: ${pt.findings} finding(s) across ${pt.commits} commit(s)`}
                    />
                    <span className="font-mono text-[11px] text-fg-muted">{pt.date.slice(5)}</span>
                  </div>
                ))}
              </div>
            </section>
          ) : null}

          <div className="grid gap-6 lg:grid-cols-2">
            <section className="space-y-2.5">
              <h2 className="text-[14px] font-semibold text-fg">Recurring findings</h2>
              {report.recurring_findings.length === 0 ? (
                <EmptyState title="No recurring findings" description="No repeated rules recorded in this window." />
              ) : (
                <div className="divide-y divide-border overflow-hidden rounded-md border border-border bg-surface">
                  {report.recurring_findings.map((rf) => (
                    <div key={rf.rule_id} className="flex items-start justify-between gap-3 px-4 py-3 text-[13px]">
                      <div className="min-w-0">
                        <Link
                          href={`/findings?selected=${rf.sample_finding_id}`}
                          className="font-medium text-fg hover:text-accent hover:underline"
                        >
                          {rf.title}
                        </Link>
                        <p className="mt-0.5 truncate font-mono text-[11px] text-fg-muted">
                          {rf.rule_id} · {rf.affected_files.join(", ")}
                        </p>
                      </div>
                      <span className="tabular-nums shrink-0 rounded border border-border bg-surface-subtle px-2 py-0.5 font-mono text-[11px] text-fg-secondary">
                        {rf.occurrences}×
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="space-y-2.5">
              <h2 className="text-[14px] font-semibold text-fg">Improvement suggestions</h2>
              {report.suggestions.length === 0 ? (
                <EmptyState title="No suggestions yet" description="Suggestions are generated from recurring evidence." />
              ) : (
                <div className="divide-y divide-border overflow-hidden rounded-md border border-border bg-surface">
                  {report.suggestions.map((s, i) => (
                    <div key={i} className="space-y-1.5 p-4 text-[13px]">
                      <div className="flex items-start justify-between gap-2">
                        <p className="font-medium text-fg">{s.title}</p>
                        <StatusBadge status="uncertain" labelOverride={s.impact_basis} />
                      </div>
                      <p className="text-[12px] leading-5 text-fg-muted">{s.rationale}</p>
                      <p className="text-[12px] leading-5 text-fg-secondary">{s.expected_benefit}</p>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>

          <div className="rounded-md border border-border bg-surface-subtle px-4 py-3 text-[12px] leading-5 text-fg-muted">
            <p className="font-medium text-fg">Methodology</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-4">
              {report.methodology_notes.map((n, i) => (
                <li key={i}>{n}</li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
}
