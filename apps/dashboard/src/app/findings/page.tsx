"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Check, RotateCcw, X } from "lucide-react";
import { api } from "@/lib/api";
import type { Explanation, Finding, OriginCandidate } from "@/lib/types";
import { useRepo } from "@/components/RepoContext";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { EmptyState, ErrorState, LoadingRows } from "@/components/States";

function FindingsInner() {
  const { selectedRepo, selectedBranch } = useRepo();
  const searchParams = useSearchParams();
  const [findings, setFindings] = useState<Finding[]>([]);
  const [category, setCategory] = useState("");
  const [priority, setPriority] = useState("");
  const [confidence, setConfidence] = useState("");
  const [reviewStatus, setReviewStatus] = useState("");
  const [selectedId, setSelectedId] = useState<string>(searchParams.get("selected") || "");
  const [detail, setDetail] = useState<{ finding: Finding; origin_candidates: OriginCandidate[] } | null>(null);
  const [explanation, setExplanation] = useState<Explanation | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const hasFilters = Boolean(category || priority || confidence || reviewStatus);

  const load = useCallback(async () => {
    if (!selectedRepo) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.listFindings(selectedRepo.id, {
        branch: selectedBranch || undefined,
        category: category || undefined,
        priority: priority || undefined,
        confidence: confidence || undefined,
        review_status: reviewStatus || undefined,
      });
      setFindings(res.items);
      if (!selectedId && res.items.length > 0) setSelectedId(res.items[0].id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load findings.");
    } finally {
      setLoading(false);
    }
  }, [selectedRepo, selectedBranch, category, priority, confidence, reviewStatus, selectedId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      setExplanation(null);
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const d = await api.getFindingDetail(selectedId);
        if (!cancelled) setDetail(d);
        const exp = await api.getFindingExplanation(selectedId);
        if (!cancelled) setExplanation(exp);
      } catch {
        // leave partial detail available
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  const review = async (disposition: "confirmed" | "dismissed" | "open") => {
    if (!detail) return;
    setSaving(true);
    try {
      const updated = await api.reviewFinding(detail.finding.id, disposition);
      setDetail((prev) => (prev ? { ...prev, finding: updated } : null));
      setFindings((prev) => prev.map((f) => (f.id === updated.id ? updated : f)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update review status.");
    } finally {
      setSaving(false);
    }
  };

  if (!selectedRepo) {
    return <EmptyState title="Select a repository" description="Connect a repository in Settings to review static findings." />;
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Findings"
        description="Observed and inferred issues across analyzed revisions. Human review is required before applying changes."
        meta={
          <span className="tabular-nums">
            <span className="font-medium text-fg">{findings.length}</span> finding{findings.length === 1 ? "" : "s"} shown
          </span>
        }
      />

      {/* Filter toolbar */}
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Filter by category" value={category} onChange={(e) => setCategory(e.target.value)} className="rounded-md border border-border bg-surface px-2.5 py-1.5 text-[12px] text-fg transition-colors hover:border-border-strong">
          <option value="">All categories</option>
          <option value="functional_correctness">Functional correctness</option>
          <option value="complexity">Complexity</option>
          <option value="duplication">Duplication</option>
          <option value="maintainability">Maintainability</option>
          <option value="performance">Performance</option>
        </select>
        <select aria-label="Filter by priority" value={priority} onChange={(e) => setPriority(e.target.value)} className="rounded-md border border-border bg-surface px-2.5 py-1.5 text-[12px] text-fg transition-colors hover:border-border-strong">
          <option value="">All priorities</option>
          <option value="critical">Critical</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>
        <select aria-label="Filter by confidence" value={confidence} onChange={(e) => setConfidence(e.target.value)} className="rounded-md border border-border bg-surface px-2.5 py-1.5 text-[12px] text-fg transition-colors hover:border-border-strong">
          <option value="">All confidence</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
          <option value="uncertain">Uncertain</option>
        </select>
        <select aria-label="Filter by review status" value={reviewStatus} onChange={(e) => setReviewStatus(e.target.value)} className="rounded-md border border-border bg-surface px-2.5 py-1.5 text-[12px] text-fg transition-colors hover:border-border-strong">
          <option value="">All statuses</option>
          <option value="open">Open</option>
          <option value="confirmed">Confirmed</option>
          <option value="dismissed">Dismissed</option>
        </select>
        {hasFilters ? (
          <button
            type="button"
            onClick={() => {
              setCategory("");
              setPriority("");
              setConfidence("");
              setReviewStatus("");
            }}
            className="inline-flex items-center gap-1 rounded-md px-2 py-1.5 text-[12px] text-fg-muted transition-colors hover:bg-surface-hover hover:text-fg"
          >
            <RotateCcw className="h-3 w-3" aria-hidden="true" />
            Reset
          </button>
        ) : null}
      </div>

      {error ? <ErrorState message={error} onRetry={() => void load()} /> : null}

      {loading ? (
        <LoadingRows count={5} />
      ) : findings.length === 0 ? (
        <EmptyState
          title="No findings match these filters"
          description="Try widening your filters or running analysis on a commit."
        />
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          {/* Findings list */}
          <div className="divide-y divide-border overflow-hidden rounded-md border border-border bg-surface lg:col-span-5">
            {findings.map((f) => {
              const active = f.id === selectedId;
              return (
                <button
                  key={f.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setSelectedId(f.id)}
                  className={`relative block w-full px-4 py-3 text-left transition-colors duration-150 ${
                    active ? "bg-surface-hover" : "hover:bg-surface-subtle"
                  }`}
                >
                  {active ? (
                    <span className="absolute bottom-0 left-0 top-0 w-[2px] bg-fg" aria-hidden="true" />
                  ) : null}
                  <div className="flex items-start justify-between gap-2">
                    <p className="text-[13px] font-medium leading-snug text-fg">{f.title}</p>
                    <StatusBadge status={f.priority} />
                  </div>
                  <p className="mt-1 truncate font-mono text-[11px] text-fg-muted">
                    {f.file_path}:{f.start_line} · {f.rule_id}
                  </p>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    <StatusBadge status={f.evidence_basis} />
                    <StatusBadge status={f.confidence} labelOverride={`${f.confidence} conf.`} />
                    <StatusBadge status={f.review_status} />
                  </div>
                </button>
              );
            })}
          </div>

          {/* Sticky detail panel */}
          <div className="lg:col-span-7">
            {detail ? (
              <div className="sticky top-16 space-y-4 rounded-md border border-border bg-surface p-5">
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-3.5">
                  <div className="min-w-0">
                    <h2 className="text-[16px] font-semibold tracking-[-0.01em] text-fg">{detail.finding.title}</h2>
                    <p className="mt-1 font-mono text-[12px] text-fg-muted">
                      {detail.finding.file_path}:{detail.finding.start_line}–{detail.finding.end_line}
                      {detail.finding.symbol_name ? ` · ${detail.finding.symbol_name}` : ""}
                    </p>
                  </div>
                  <StatusBadge status={detail.finding.review_status} />
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => void review("confirmed")}
                    className="inline-flex items-center gap-1.5 rounded-md bg-fg px-3 py-1.5 text-[12px] font-medium text-bg transition-opacity hover:opacity-90 disabled:opacity-50"
                  >
                    <Check className="h-3.5 w-3.5" aria-hidden="true" /> Confirm
                  </button>
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => void review("dismissed")}
                    className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-3 py-1.5 text-[12px] font-medium text-fg transition-colors hover:bg-surface-hover disabled:opacity-50"
                  >
                    <X className="h-3.5 w-3.5" aria-hidden="true" /> Dismiss
                  </button>
                  {detail.finding.review_status !== "open" ? (
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => void review("open")}
                      className="inline-flex items-center gap-1.5 rounded-md border border-border px-2.5 py-1.5 text-[12px] text-fg-muted transition-colors hover:bg-surface-hover hover:text-fg disabled:opacity-50"
                    >
                      Reopen
                    </button>
                  ) : null}
                  {detail.finding.commit_id ? (
                    <Link
                      href={`/commits/${detail.finding.commit_id}`}
                      className="ml-auto inline-flex items-center rounded-md border border-border bg-surface-subtle px-2.5 py-1.5 font-mono text-[11px] text-fg-secondary transition-colors hover:border-border-strong hover:text-fg"
                    >
                      Commit {detail.finding.commit_sha?.slice(0, 7)}
                    </Link>
                  ) : null}
                </div>

                <div className="space-y-2 text-[13px]">
                  <p className="leading-5 text-fg-secondary">{detail.finding.description}</p>
                  <pre className="dev-scroll overflow-x-auto rounded-md border border-border bg-surface-subtle p-3 font-mono text-[12px] leading-5 text-fg">
                    {detail.finding.evidence}
                  </pre>
                </div>

                {detail.finding.suggested_action ? (
                  <div className="rounded-md border border-border bg-surface-subtle p-3.5 text-[13px]">
                    <p className="text-[11px] font-medium uppercase tracking-[0.05em] text-fg-muted">
                      Suggested action (human review required)
                    </p>
                    <p className="mt-1 leading-5 text-fg">{detail.finding.suggested_action}</p>
                  </div>
                ) : null}

                {detail.origin_candidates.length > 0 ? (
                  <div className="space-y-1.5">
                    <p className="text-[11px] font-medium uppercase tracking-[0.05em] text-fg-muted">
                      Candidate introducing commits
                    </p>
                    <div className="divide-y divide-border overflow-hidden rounded-md border border-border">
                      {detail.origin_candidates.map((oc) => (
                        <div key={oc.id} className="px-3.5 py-2.5 text-[12px]">
                          <div className="flex items-center justify-between gap-2">
                            <Link
                              href={`/commits/${oc.candidate_commit_id}`}
                              className="font-mono font-medium text-accent hover:underline"
                            >
                              #{oc.rank} {oc.candidate_sha.slice(0, 7)}
                            </Link>
                            <StatusBadge status={oc.confidence} />
                          </div>
                          <p className="mt-1 leading-4 text-fg-muted">{oc.evidence}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : null}

                {explanation ? (
                  <div className="space-y-1.5 border-t border-border pt-3.5 text-[12px]">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-fg">
                        Explanation <span className="font-mono text-fg-muted">({explanation.model_id})</span>
                      </span>
                      <StatusBadge status={explanation.status} />
                    </div>
                    <p className="leading-5 text-fg-secondary">{explanation.content.summary}</p>
                    {explanation.content.uncertainty ? (
                      <p className="text-fg-muted italic">{explanation.content.uncertainty}</p>
                    ) : null}
                  </div>
                ) : null}
              </div>
            ) : (
              <EmptyState
                title="Select a finding"
                description="Choose a finding from the list to inspect evidence, origin candidates, and review controls."
              />
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export default function FindingsPage() {
  return (
    <Suspense fallback={<LoadingRows count={5} />}>
      <FindingsInner />
    </Suspense>
  );
}
