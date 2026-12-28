"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Check, Copy, RefreshCw } from "lucide-react";
import { api, formatRelativeTime } from "@/lib/api";
import type { CommitDetail } from "@/lib/types";
import { CodeDiffViewer } from "@/components/CodeDiffViewer";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { EmptyState, ErrorState, LoadingRows, PartialBanner } from "@/components/States";

type Tab = "changes" | "findings" | "tests" | "explanation";

export default function CommitDetailPage() {
  const params = useParams<{ id: string }>();
  const commitId = params?.id || "";
  const [commit, setCommit] = useState<CommitDetail | null>(null);
  const [tab, setTab] = useState<Tab>("changes");
  const [loading, setLoading] = useState(true);
  const [rerunning, setRerunning] = useState(false);
  const [copiedSha, setCopiedSha] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!commitId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.getCommit(commitId);
      setCommit(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load commit.");
    } finally {
      setLoading(false);
    }
  }, [commitId]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleReanalyze = async () => {
    if (!commit) return;
    setRerunning(true);
    setError(null);
    try {
      await api.triggerAnalysis(commit.id, true);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reanalysis failed.");
    } finally {
      setRerunning(false);
    }
  };

  const copySha = async () => {
    if (!commit) return;
    await navigator.clipboard?.writeText(commit.sha);
    setCopiedSha(true);
    setTimeout(() => setCopiedSha(false), 1400);
  };

  if (loading) return <LoadingRows count={6} />;
  if (error) return <ErrorState message={error} onRetry={() => void load()} />;
  if (!commit) return <EmptyState title="Commit not found" description="Check the commit identifier and try again." />;

  const tabs: Array<{ id: Tab; label: string; count?: number }> = [
    { id: "changes", label: "Changes", count: commit.file_revisions.length || commit.changed_files.length },
    { id: "findings", label: "Findings", count: commit.findings.length },
    { id: "tests", label: "Tests", count: commit.test_runs.reduce((a, tr) => a + tr.results.length, 0) },
    { id: "explanation", label: "Explanation" },
  ];

  return (
    <div className="space-y-5">
      <Link href="/commits" className="inline-flex items-center gap-1.5 text-[12px] text-fg-muted transition-colors hover:text-fg">
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" /> Back to commits
      </Link>

      <PageHeader
        title={commit.message.split("\n")[0]}
        meta={
          <>
            <button
              type="button"
              onClick={() => void copySha()}
              className="inline-flex items-center gap-1 rounded border border-border bg-surface-subtle px-1.5 py-0.5 font-mono text-[11px] text-fg transition-colors hover:border-border-strong"
              aria-label="Copy full commit SHA"
            >
              {commit.sha.slice(0, 12)}
              {copiedSha ? <Check className="h-3 w-3 text-success" aria-hidden="true" /> : <Copy className="h-3 w-3 text-fg-muted" aria-hidden="true" />}
            </button>
            <span aria-hidden="true">·</span>
            <span>{commit.author_name}</span>
            <span aria-hidden="true">·</span>
            <span>{formatRelativeTime(commit.committed_at)}</span>
            {commit.branch_name ? (
              <>
                <span aria-hidden="true">·</span>
                <span className="font-mono text-fg-secondary">{commit.branch_name}</span>
              </>
            ) : null}
            {commit.latest_analysis ? <StatusBadge status={commit.latest_analysis.status} /> : null}
            {commit.latest_analysis?.duration_ms ? (
              <span className="tabular-nums font-mono text-[11px]">
                {(commit.latest_analysis.duration_ms / 1000).toFixed(1)}s
              </span>
            ) : null}
          </>
        }
        actions={
          <button
            type="button"
            onClick={() => void handleReanalyze()}
            disabled={rerunning}
            className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-3 py-1.5 text-[12px] font-medium text-fg transition-colors hover:border-border-strong hover:bg-surface-hover disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${rerunning ? "animate-spin" : ""}`} aria-hidden="true" />
            {rerunning ? "Analyzing…" : "Reanalyze"}
          </button>
        }
      />

      {commit.latest_analysis?.status === "partial" ? (
        <PartialBanner title="Partial analysis" notes={commit.latest_analysis.partial_notes} />
      ) : null}

      <div role="tablist" aria-label="Commit details sections" className="flex gap-1 overflow-x-auto border-b border-border">
        {tabs.map((t) => (
          <button
            key={t.id}
            role="tab"
            type="button"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={`-mb-px inline-flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-[13px] font-medium transition-colors ${
              tab === t.id ? "border-fg text-fg" : "border-transparent text-fg-muted hover:text-fg"
            }`}
          >
            {t.label}
            {typeof t.count === "number" ? (
              <span className="tabular-nums rounded border border-border bg-surface-subtle px-1.5 py-0 font-mono text-[10px] leading-4 text-fg-muted">
                {t.count}
              </span>
            ) : null}
          </button>
        ))}
      </div>

      {tab === "changes" ? (
        <div className="space-y-4">
          {commit.file_revisions.length === 0 ? (
            <EmptyState
              title="No changed files stored"
              description="Changed file metadata was not supplied with this commit event."
            />
          ) : (
            commit.file_revisions.map((fr) => (
              <CodeDiffViewer
                key={fr.id}
                diff={{
                  path: fr.path,
                  status: fr.parse_status,
                  language: fr.language,
                  additions: fr.additions,
                  deletions: fr.deletions,
                  patch: fr.patch,
                  footer:
                    fr.symbols.length > 0 || fr.error_message ? (
                      <div className="space-y-1">
                        {fr.symbols.length > 0 ? (
                          <p>
                            <span className="font-medium text-fg">Symbols ({fr.symbols.length}): </span>
                            <span className="font-mono text-[11px]">
                              {fr.symbols.slice(0, 10).map((s) => `${s.name} (${s.kind})`).join(", ")}
                            </span>
                          </p>
                        ) : null}
                        {fr.error_message ? <p className="text-fg-muted">{fr.error_message}</p> : null}
                      </div>
                    ) : null,
                }}
              />
            ))
          )}
        </div>
      ) : null}

      {tab === "findings" ? (
        commit.findings.length === 0 ? (
          <EmptyState title="No findings reported" description="The active static analyzer reported no issues for this revision." />
        ) : (
          <div className="divide-y divide-border overflow-hidden rounded-md border border-border bg-surface">
            {commit.findings.map((f) => (
              <div key={f.id} className="space-y-2.5 p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <Link href={`/findings?selected=${f.id}`} className="text-[14px] font-medium text-fg hover:text-accent hover:underline">
                      {f.title}
                    </Link>
                    <p className="mt-0.5 font-mono text-[12px] text-fg-muted">
                      {f.file_path}:{f.start_line}–{f.end_line} · {f.rule_id}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <StatusBadge status={f.priority} />
                    <StatusBadge status={f.evidence_basis} />
                    <StatusBadge status={f.review_status} />
                  </div>
                </div>
                <pre className="dev-scroll overflow-x-auto rounded border border-border bg-surface-subtle p-3 font-mono text-[12px] leading-5 text-fg-secondary">
                  {f.evidence}
                </pre>
              </div>
            ))}
          </div>
        )
      ) : null}

      {tab === "tests" ? (
        commit.test_runs.length === 0 ? (
          <EmptyState
            title="No CI test results attached"
            description="Import JSON/JUnit results via /v1/commits/{id}/tests or sync GitHub Actions artifacts via /tests/sync-github."
          />
        ) : (
          <div className="space-y-4">
            {commit.test_runs.map((tr) => (
              <div key={tr.id} className="overflow-hidden rounded-md border border-border bg-surface">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-surface-subtle px-4 py-2.5">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[12px] font-medium text-fg">{tr.provider_run_id}</span>
                    <StatusBadge status={tr.outcome} />
                  </div>
                  <span className="font-mono text-[11px] text-fg-muted">
                    {Object.entries(tr.environment).map(([k, v]) => `${k}=${v}`).join(" · ") || "env unspecified"}
                  </span>
                </div>
                <div className="divide-y divide-border">
                  {tr.results.map((r) => (
                    <div key={r.id} className="flex items-start justify-between gap-4 px-4 py-2.5 text-[13px]">
                      <div className="min-w-0">
                        <p className="truncate font-mono text-[12px] text-fg">{r.stable_test_id}</p>
                        {r.failure_summary ? <p className="mt-0.5 text-[12px] text-danger">{r.failure_summary}</p> : null}
                      </div>
                      <div className="flex shrink-0 items-center gap-2.5">
                        {typeof r.duration_ms === "number" ? (
                          <span className="tabular-nums font-mono text-[11px] text-fg-muted">{r.duration_ms}ms</span>
                        ) : null}
                        <StatusBadge status={r.outcome} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )
      ) : null}

      {tab === "explanation" ? (
        commit.explanation ? (
          <div className="space-y-5 rounded-md border border-border bg-surface p-5">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-[14px] font-semibold text-fg">Evidence summary</h2>
                <StatusBadge status={commit.explanation.status} />
                <StatusBadge status={commit.explanation.content.confidence || "uncertain"} />
              </div>
              <span className="font-mono text-[11px] text-fg-muted">
                {commit.explanation.model_id} · {commit.explanation.prompt_version}
              </span>
            </div>

            <p className="max-w-3xl text-[14px] leading-6 text-fg">{commit.explanation.content.summary}</p>

            {commit.explanation.content.observations?.length ? (
              <div className="space-y-1.5">
                <h3 className="text-[11px] font-medium uppercase tracking-[0.05em] text-fg-muted">Observations</h3>
                <ul className="list-disc space-y-1 pl-5 text-[13px] leading-5 text-fg-secondary">
                  {commit.explanation.content.observations.map((o, i) => (
                    <li key={i}>{o}</li>
                  ))}
                </ul>
              </div>
            ) : null}

            {commit.explanation.content.hypotheses?.length ? (
              <div className="space-y-1.5 rounded-md border border-warning/25 bg-warning-bg p-3.5">
                <h3 className="text-[11px] font-medium uppercase tracking-[0.05em] text-warning">
                  Hypotheses (inferred — verify before acting)
                </h3>
                <ul className="list-disc space-y-1 pl-5 text-[13px] leading-5 text-fg">
                  {commit.explanation.content.hypotheses.map((h, i) => (
                    <li key={i}>{h}</li>
                  ))}
                </ul>
              </div>
            ) : null}

            {commit.explanation.content.suggested_actions?.length ? (
              <div className="space-y-1.5">
                <h3 className="text-[11px] font-medium uppercase tracking-[0.05em] text-fg-muted">
                  Suggested actions (review required)
                </h3>
                <ul className="list-disc space-y-1 pl-5 text-[13px] leading-5 text-fg-secondary">
                  {commit.explanation.content.suggested_actions.map((a, i) => (
                    <li key={i}>{a}</li>
                  ))}
                </ul>
              </div>
            ) : null}

            {commit.explanation.evidence_references?.length ? (
              <div className="space-y-1.5">
                <h3 className="text-[11px] font-medium uppercase tracking-[0.05em] text-fg-muted">Evidence references</h3>
                <div className="flex flex-wrap gap-1.5">
                  {commit.explanation.evidence_references.map((ref, i) => (
                    <span
                      key={i}
                      className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 font-mono text-[11px] ${
                        ref.verified
                          ? "border-border bg-surface-subtle text-fg-secondary"
                          : "border-danger/30 bg-danger-bg text-danger"
                      }`}
                    >
                      {ref.label} {ref.verified ? "✓" : "(unverified)"}
                    </span>
                  ))}
                </div>
              </div>
            ) : null}

            {commit.explanation.content.limitations?.length ? (
              <div className="rounded-md border border-border bg-surface-subtle px-3.5 py-2.5 text-[12px] leading-5 text-fg-muted">
                <strong className="font-medium text-fg">Limitations:</strong> {commit.explanation.content.limitations.join(" ")}
              </div>
            ) : null}
          </div>
        ) : (
          <EmptyState title="No explanation generated" description="Run reanalysis to produce an evidence-grounded summary." />
        )
      ) : null}
    </div>
  );
}
