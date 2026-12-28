"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { api } from "@/lib/api";
import type { CommitSummary, Comparison } from "@/lib/types";
import { useRepo } from "@/components/RepoContext";
import { CodeDiffViewer } from "@/components/CodeDiffViewer";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { EmptyState, ErrorState, LoadingRows, PartialBanner } from "@/components/States";

function CompareInner() {
  const { selectedRepo } = useRepo();
  const searchParams = useSearchParams();
  const [commits, setCommits] = useState<CommitSummary[]>([]);
  const [baselineId, setBaselineId] = useState(searchParams.get("baseline") || "");
  const [currentId, setCurrentId] = useState(searchParams.get("current") || "");
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [activeTab, setActiveTab] = useState<"diffs" | "findings" | "tests">("diffs");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedRepo) return;
    let cancelled = false;
    void (async () => {
      try {
        const res = await api.listCommits(selectedRepo.id, { page_size: 50 });
        if (cancelled) return;
        setCommits(res.items);
        if (!baselineId && res.items.length >= 2) {
          setBaselineId(res.items[1].id);
        }
        if (!currentId && res.items.length >= 1) {
          setCurrentId(res.items[0].id);
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load commits.");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedRepo, baselineId, currentId]);

  const runCompare = useCallback(async () => {
    if (!baselineId || !currentId || baselineId === currentId) return;
    setLoading(true);
    setError(null);
    try {
      const comp = await api.compareCommits(baselineId, currentId);
      setComparison(comp);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to compare commits.");
    } finally {
      setLoading(false);
    }
  }, [baselineId, currentId]);

  useEffect(() => {
    void runCompare();
  }, [runCompare]);

  if (!selectedRepo) {
    return <EmptyState title="Select a repository" description="Connect a repository in Settings to compare commits." />;
  }

  const diffs = comparison?.file_diffs || [];
  const findingChanges = comparison?.result_summary.finding_changes || [];
  const testTransitions = comparison?.result_summary.test_transitions || [];

  return (
    <div className="space-y-5">
      <Link href="/regressions" className="inline-flex items-center gap-1.5 text-[12px] text-fg-muted transition-colors hover:text-fg">
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" /> Back to regressions
      </Link>

      <PageHeader
        title="Compare Commits"
        description="Inspect file diffs, finding changes, and test transitions between any two revisions."
        actions={
          <div className="flex flex-wrap items-end gap-2">
            <div>
              <label htmlFor="baseline-select" className="mb-1 block text-[10px] font-medium uppercase tracking-[0.06em] text-fg-muted">
                Baseline
              </label>
              <select
                id="baseline-select"
                value={baselineId}
                onChange={(e) => setBaselineId(e.target.value)}
                className="rounded-md border border-border bg-surface px-2.5 py-1.5 font-mono text-[12px] text-fg transition-colors hover:border-border-strong"
              >
                {commits.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.short_sha} — {c.message.split("\n")[0].slice(0, 32)}
                  </option>
                ))}
              </select>
            </div>
            <span className="pb-2 text-fg-muted" aria-hidden="true">→</span>
            <div>
              <label htmlFor="current-select" className="mb-1 block text-[10px] font-medium uppercase tracking-[0.06em] text-fg-muted">
                Current
              </label>
              <select
                id="current-select"
                value={currentId}
                onChange={(e) => setCurrentId(e.target.value)}
                className="rounded-md border border-border bg-surface px-2.5 py-1.5 font-mono text-[12px] text-fg transition-colors hover:border-border-strong"
              >
                {commits.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.short_sha} — {c.message.split("\n")[0].slice(0, 32)}
                  </option>
                ))}
              </select>
            </div>
          </div>
        }
      />

      {baselineId && currentId && baselineId === currentId ? (
        <EmptyState title="Choose two different commits" description="Select a distinct baseline and current commit to view diffs and finding changes." />
      ) : null}

      {error ? <ErrorState message={error} onRetry={() => void runCompare()} /> : null}
      {loading ? <LoadingRows count={5} /> : null}

      {comparison && !loading && baselineId !== currentId ? (
        <div className="space-y-5">
          <div className="grid grid-cols-2 divide-x divide-y divide-border overflow-hidden rounded-md border border-border bg-surface md:grid-cols-5 md:divide-y-0">
            <div className="p-3.5">
              <p className="text-[11px] font-medium uppercase tracking-[0.04em] text-fg-muted">Files</p>
              <p className="tabular-nums mt-1 text-[20px] font-semibold tracking-[-0.02em] text-fg">{diffs.length}</p>
            </div>
            <div className="p-3.5">
              <p className="text-[11px] font-medium uppercase tracking-[0.04em] text-fg-muted">New findings</p>
              <p className="tabular-nums mt-1 text-[20px] font-semibold tracking-[-0.02em] text-danger">
                {comparison.result_summary.new_findings}
              </p>
            </div>
            <div className="p-3.5">
              <p className="text-[11px] font-medium uppercase tracking-[0.04em] text-fg-muted">Resolved</p>
              <p className="tabular-nums mt-1 text-[20px] font-semibold tracking-[-0.02em] text-success">
                {comparison.result_summary.resolved_findings}
              </p>
            </div>
            <div className="p-3.5">
              <p className="text-[11px] font-medium uppercase tracking-[0.04em] text-fg-muted">Regressions</p>
              <p className="tabular-nums mt-1 text-[20px] font-semibold tracking-[-0.02em] text-danger">
                {comparison.result_summary.regressions}
              </p>
            </div>
            <div className="p-3.5">
              <p className="text-[11px] font-medium uppercase tracking-[0.04em] text-fg-muted">Missing / skipped</p>
              <p className="tabular-nums mt-1 text-[20px] font-semibold tracking-[-0.02em] text-fg-muted">
                {comparison.result_summary.missing_tests} / {comparison.result_summary.skipped_tests}
              </p>
            </div>
          </div>

          {comparison.compatibility_notes ? (
            <PartialBanner title="Comparison note" notes={[comparison.compatibility_notes]} />
          ) : null}

          <div role="tablist" aria-label="Comparison sections" className="flex gap-1 overflow-x-auto border-b border-border">
            {[
              { id: "diffs" as const, label: "File diffs", count: diffs.length },
              { id: "findings" as const, label: "Finding changes", count: findingChanges.length },
              { id: "tests" as const, label: "Test transitions", count: testTransitions.length },
            ].map((t) => (
              <button
                key={t.id}
                role="tab"
                type="button"
                aria-selected={activeTab === t.id}
                onClick={() => setActiveTab(t.id)}
                className={`-mb-px inline-flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-[13px] font-medium transition-colors ${
                  activeTab === t.id ? "border-fg text-fg" : "border-transparent text-fg-muted hover:text-fg"
                }`}
              >
                {t.label}
                <span className="tabular-nums rounded border border-border bg-surface-subtle px-1.5 py-0 font-mono text-[10px] leading-4 text-fg-muted">
                  {t.count}
                </span>
              </button>
            ))}
          </div>

          {activeTab === "diffs" ? (
            diffs.length === 0 ? (
              <EmptyState title="No file diffs recorded" description="No FileRevision records exist for the selected commits." />
            ) : (
              <div className="space-y-4">
                {diffs.map((d) => (
                  <CodeDiffViewer
                    key={d.path}
                    diff={{
                      path: d.path,
                      status: d.status,
                      language: d.language,
                      baseline_hash: d.baseline_hash,
                      current_hash: d.current_hash,
                      baseline_content: d.baseline_content,
                      current_content: d.current_content,
                      patch: d.patch,
                    }}
                  />
                ))}
              </div>
            )
          ) : null}

          {activeTab === "findings" ? (
            findingChanges.length === 0 ? (
              <EmptyState title="No finding changes" description="Neither commit produced differing static findings." />
            ) : (
              <div className="divide-y divide-border overflow-hidden rounded-md border border-border bg-surface">
                {findingChanges.map((fc, idx) => (
                  <div key={`${fc.rule_id}-${fc.file_path}-${idx}`} className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 text-[13px]">
                    <div className="min-w-0">
                      {fc.finding_id ? (
                        <Link href={`/findings?selected=${fc.finding_id}`} className="font-medium text-fg hover:text-accent hover:underline">
                          {fc.title}
                        </Link>
                      ) : (
                        <p className="font-medium text-fg">{fc.title}</p>
                      )}
                      <p className="mt-0.5 font-mono text-[11px] text-fg-muted">
                        {fc.file_path}{fc.start_line ? `:${fc.start_line}` : ""} · {fc.rule_id}
                      </p>
                    </div>
                    <StatusBadge
                      status={fc.status === "new" ? "failed" : fc.status === "resolved" ? "passed" : "open"}
                      labelOverride={fc.status}
                    />
                  </div>
                ))}
              </div>
            )
          ) : null}

          {activeTab === "tests" ? (
            testTransitions.length === 0 ? (
              <EmptyState title="No test transitions" description="No CI test runs are attached to both commits." />
            ) : (
              <div className="divide-y divide-border overflow-hidden rounded-md border border-border bg-surface">
                {testTransitions.map((t) => (
                  <div key={t.stable_test_id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 text-[13px]">
                    <div className="min-w-0">
                      <p className="truncate font-mono text-[12px] text-fg">{t.stable_test_id}</p>
                      {t.failure_summary ? <p className="mt-0.5 text-[12px] text-danger">{t.failure_summary}</p> : null}
                    </div>
                    <div className="flex shrink-0 items-center gap-2 font-mono text-[11px]">
                      <span className="text-fg-muted">{t.baseline_outcome}</span>
                      <span aria-hidden="true" className="text-fg-muted">→</span>
                      <span className="text-fg">{t.current_outcome}</span>
                      <StatusBadge status={t.classification} />
                    </div>
                  </div>
                ))}
              </div>
            )
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export default function ComparePage() {
  return (
    <Suspense fallback={<LoadingRows count={5} />}>
      <CompareInner />
    </Suspense>
  );
}
