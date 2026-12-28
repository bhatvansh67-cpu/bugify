"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Check, FileDiff, X } from "lucide-react";
import { api } from "@/lib/api";
import type { Comparison } from "@/lib/types";
import { useRepo } from "@/components/RepoContext";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { EmptyState, ErrorState, LoadingRows, PartialBanner } from "@/components/States";

export default function RegressionsPage() {
  const { selectedRepo } = useRepo();
  const [comparisons, setComparisons] = useState<Comparison[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!selectedRepo) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.listRegressions(selectedRepo.id);
      setComparisons(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load regressions.");
    } finally {
      setLoading(false);
    }
  }, [selectedRepo]);

  useEffect(() => {
    void load();
  }, [load]);

  const validate = async (compId: string, ocId: string, status: "confirmed" | "dismissed") => {
    try {
      const updated = await api.validateOrigin(ocId, status);
      setComparisons((prev) =>
        prev.map((c) =>
          c.id === compId
            ? { ...c, origin_candidates: c.origin_candidates.map((o) => (o.id === ocId ? updated : o)) }
            : c
        )
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update validation status.");
    }
  };

  if (!selectedRepo) {
    return (
      <EmptyState
        title="Select a repository"
        description="Connect a repository in Settings to inspect test regressions and candidate origins."
      />
    );
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Regressions & Origins"
        description="Passing-to-failing test transitions between comparable runs. Missing or skipped tests are never reported as failures."
        actions={
          <Link
            href="/compare"
            className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-3 py-1.5 text-[12px] font-medium text-fg transition-colors hover:border-border-strong hover:bg-surface-hover"
          >
            <FileDiff className="h-3.5 w-3.5" aria-hidden="true" />
            Compare any two commits
          </Link>
        }
      />

      {error ? <ErrorState message={error} onRetry={() => void load()} /> : null}

      {loading ? (
        <LoadingRows count={4} />
      ) : comparisons.length === 0 ? (
        <EmptyState
          title="No commit comparisons recorded"
          description="Import CI test runs for two commits or open Compare to detect regressions and rank origin candidates."
        />
      ) : (
        <div className="space-y-5">
          {comparisons.map((comp) => {
            const s = comp.result_summary;
            return (
              <section key={comp.id} className="overflow-hidden rounded-md border border-border bg-surface">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-surface-subtle px-4 py-3">
                  <div className="flex flex-wrap items-center gap-2 text-[13px]">
                    <span className="text-[12px] text-fg-muted">Baseline</span>
                    <Link
                      href={`/commits/${comp.baseline_commit_id}`}
                      className="rounded border border-border bg-surface px-1.5 py-0.5 font-mono text-[12px] font-medium text-accent hover:border-border-strong hover:underline"
                    >
                      {comp.baseline_sha.slice(0, 7)}
                    </Link>
                    <span aria-hidden="true" className="text-fg-muted">→</span>
                    <span className="text-[12px] text-fg-muted">Current</span>
                    <Link
                      href={`/commits/${comp.current_commit_id}`}
                      className="rounded border border-border bg-surface px-1.5 py-0.5 font-mono text-[12px] font-medium text-accent hover:border-border-strong hover:underline"
                    >
                      {comp.current_sha.slice(0, 7)}
                    </Link>
                    <Link
                      href={`/compare?baseline=${comp.baseline_commit_id}&current=${comp.current_commit_id}`}
                      className="ml-1 inline-flex items-center gap-1 rounded-md border border-border bg-surface px-2 py-0.5 text-[11px] font-medium text-fg transition-colors hover:border-border-strong hover:bg-surface-hover"
                    >
                      <FileDiff className="h-3 w-3" aria-hidden="true" />
                      Open diff compare
                    </Link>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {s.regressions > 0 ? <StatusBadge status="regression" labelOverride={`${s.regressions} regression(s)`} /> : null}
                    {s.missing_tests > 0 ? <StatusBadge status="missing" labelOverride={`${s.missing_tests} missing`} /> : null}
                    {s.skipped_tests > 0 ? <StatusBadge status="skipped" labelOverride={`${s.skipped_tests} skipped`} /> : null}
                    {s.uncertain ? <StatusBadge status="uncertain" /> : null}
                  </div>
                </div>

                {comp.compatibility_notes ? (
                  <div className="border-b border-border p-3">
                    <PartialBanner title="Comparison note" notes={[comp.compatibility_notes]} />
                  </div>
                ) : null}

                {s.test_transitions?.length ? (
                  <div className="divide-y divide-border">
                    {s.test_transitions.map((t) => (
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
                ) : null}

                {comp.origin_candidates.length > 0 ? (
                  <div className="border-t border-border bg-surface-subtle/60 p-4">
                    <h2 className="text-[11px] font-medium uppercase tracking-[0.05em] text-fg-muted">
                      Candidate introducing commits
                    </h2>
                    <div className="mt-2 divide-y divide-border overflow-hidden rounded-md border border-border bg-surface">
                      {comp.origin_candidates.map((oc) => (
                        <div key={oc.id} className="flex flex-wrap items-start justify-between gap-3 p-3.5 text-[13px]">
                          <div className="min-w-0 space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="tabular-nums font-mono text-[11px] text-fg-muted">#{oc.rank}</span>
                              <Link
                                href={`/commits/${oc.candidate_commit_id}`}
                                className="font-mono text-[12px] font-medium text-accent hover:underline"
                              >
                                {oc.candidate_sha.slice(0, 7)}
                              </Link>
                              <span className="truncate font-medium text-fg">{oc.candidate_message}</span>
                              <StatusBadge status={oc.confidence} />
                              <StatusBadge status={oc.validation_status} />
                            </div>
                            <p className="text-[12px] leading-5 text-fg-muted">{oc.evidence}</p>
                          </div>
                          <div className="flex shrink-0 gap-1.5">
                            <button
                              type="button"
                              onClick={() => void validate(comp.id, oc.id, "confirmed")}
                              className="inline-flex items-center gap-1 rounded-md border border-border bg-surface px-2.5 py-1 text-[11px] font-medium text-fg transition-colors hover:bg-surface-hover"
                            >
                              <Check className="h-3 w-3" aria-hidden="true" /> Confirm
                            </button>
                            <button
                              type="button"
                              onClick={() => void validate(comp.id, oc.id, "dismissed")}
                              className="inline-flex items-center gap-1 rounded-md border border-border bg-surface px-2.5 py-1 text-[11px] font-medium text-fg-muted transition-colors hover:bg-surface-hover hover:text-fg"
                            >
                              <X className="h-3 w-3" aria-hidden="true" /> Dismiss
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : null}
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
