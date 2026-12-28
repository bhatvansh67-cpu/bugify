"use client";

import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api, formatRelativeTime } from "@/lib/api";
import type { AiRuntimeStatus } from "@/lib/types";
import { useRepo } from "@/components/RepoContext";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";

const AI_STATUS_LABELS: Record<AiRuntimeStatus["status"], { badge: string; label: string }> = {
  available: { badge: "completed", label: "AI available" },
  model_missing: { badge: "partial", label: "Model missing" },
  unavailable: { badge: "unavailable", label: "AI unavailable" },
  misconfigured: { badge: "failed", label: "Misconfigured" },
};

export default function SettingsPage() {
  const { selectedRepo, refreshRepositories } = useRepo();
  const [owner, setOwner] = useState("");
  const [name, setName] = useState("");
  const [defaultBranch, setDefaultBranch] = useState("main");
  const [syncFromGithub, setSyncFromGithub] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);
  const [busy, setBusy] = useState(false);

  const [aiStatus, setAiStatus] = useState<AiRuntimeStatus | null>(null);
  const [aiLoading, setAiLoading] = useState(false);

  const loadAiStatus = useCallback(async () => {
    setAiLoading(true);
    try {
      const status = await api.getAiStatus();
      setAiStatus(status);
    } catch {
      setAiStatus({
        status: "unavailable",
        provider: "ollama",
        base_url: "unreachable",
        configured_model: "—",
        model_available: false,
        installed_models: [],
        loaded_models: [],
        max_concurrency: 1,
        message: "Unable to query /v1/ai/status from the backend.",
        guidance: "Verify the FastAPI backend is running.",
        last_inference: null,
      });
    } finally {
      setAiLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAiStatus();
  }, [loadAiStatus]);

  const handleConnect = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!owner.trim() || !name.trim()) return;
    setBusy(true);
    setStatusMsg(null);
    setErrorMsg(null);
    try {
      await api.connectRepository({
        owner: owner.trim(),
        name: name.trim(),
        default_branch: defaultBranch.trim() || "main",
        sync_from_github: syncFromGithub,
      });
      setOwner("");
      setName("");
      setStatusMsg("Repository connected.");
      await refreshRepositories();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to connect repository.");
    } finally {
      setBusy(false);
    }
  };

  const toggleBranch = async (branchName: string, currentlyEnabled: boolean) => {
    if (!selectedRepo) return;
    const nextBranches = selectedRepo.branches
      .filter((b) => (b.name === branchName ? !currentlyEnabled : b.monitoring_enabled))
      .map((b) => b.name);
    setBusy(true);
    setStatusMsg(null);
    setErrorMsg(null);
    try {
      await api.updateRepository(selectedRepo.id, { monitored_branches: nextBranches });
      setStatusMsg("Branch monitoring updated.");
      await refreshRepositories();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to update branch settings.");
    } finally {
      setBusy(false);
    }
  };

  const handleDisconnect = async () => {
    if (!selectedRepo) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      await api.disconnectRepository(selectedRepo.id);
      setConfirmDisconnect(false);
      setStatusMsg("Repository disconnected. Future push events will be ignored.");
      await refreshRepositories();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to disconnect repository.");
    } finally {
      setBusy(false);
    }
  };

  const aiBadge = aiStatus ? AI_STATUS_LABELS[aiStatus.status] : null;

  return (
    <div className="max-w-3xl space-y-6">
      <PageHeader
        title="Settings"
        description="Manage local AI inference runtime, repository connections, and monitored branches."
      />

      {statusMsg ? (
        <div role="status" className="rounded-md border border-success/30 bg-success-bg px-3.5 py-2 text-[13px] text-success">
          {statusMsg}
        </div>
      ) : null}
      {errorMsg ? (
        <div role="alert" className="rounded-md border border-danger/30 bg-danger-bg px-3.5 py-2 text-[13px] text-danger">
          {errorMsg}
        </div>
      ) : null}

      {/* Local AI Runtime */}
      <section aria-labelledby="local-ai-heading" className="overflow-hidden rounded-md border border-border bg-surface">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border bg-surface-subtle px-5 py-3.5">
          <div>
            <h2 id="local-ai-heading" className="text-[14px] font-semibold text-fg">
              Local AI runtime
            </h2>
            <p className="mt-0.5 text-[12px] text-fg-muted">
              Self-hosted open-source inference only. No external API keys or subscriptions required.
            </p>
          </div>
          <div className="flex items-center gap-2">
            {aiBadge ? <StatusBadge status={aiBadge.badge} labelOverride={aiBadge.label} /> : null}
            <button
              type="button"
              onClick={() => void loadAiStatus()}
              disabled={aiLoading}
              className="inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-2.5 py-1 text-[12px] font-medium text-fg transition-colors hover:border-border-strong hover:bg-surface-hover disabled:opacity-50"
            >
              <RefreshCw className={`h-3 w-3 ${aiLoading ? "animate-spin" : ""}`} aria-hidden="true" />
              Check
            </button>
          </div>
        </div>

        {aiStatus ? (
          <div className="space-y-4 p-5 text-[13px]">
            <dl className="grid grid-cols-1 gap-x-6 gap-y-3 rounded-md border border-border bg-surface-subtle p-3.5 sm:grid-cols-2">
              <div>
                <dt className="text-[10px] font-medium uppercase tracking-[0.06em] text-fg-muted">Provider</dt>
                <dd className="mt-0.5 font-mono text-[12px] text-fg">{aiStatus.provider}</dd>
              </div>
              <div>
                <dt className="text-[10px] font-medium uppercase tracking-[0.06em] text-fg-muted">Configured model</dt>
                <dd className="mt-0.5 font-mono text-[12px] text-fg">{aiStatus.configured_model || "—"}</dd>
              </div>
              <div>
                <dt className="text-[10px] font-medium uppercase tracking-[0.06em] text-fg-muted">Endpoint</dt>
                <dd className="mt-0.5 truncate font-mono text-[12px] text-fg">{aiStatus.base_url || "—"}</dd>
              </div>
              <div>
                <dt className="text-[10px] font-medium uppercase tracking-[0.06em] text-fg-muted">Model status</dt>
                <dd className="mt-0.5 text-[12px] text-fg">
                  {aiStatus.model_available ? "Installed locally" : "Not installed"} · concurrency cap{" "}
                  <span className="tabular-nums font-mono">{aiStatus.max_concurrency}</span>
                </dd>
              </div>
            </dl>

            <p className="text-[12px] text-fg-muted">{aiStatus.message}</p>

            {aiStatus.guidance ? (
              <div className="rounded-md border border-border bg-bg px-3.5 py-2 text-[12px] text-fg-muted">
                <span className="font-medium text-fg">Setup guidance: </span>
                <span className="font-mono">{aiStatus.guidance}</span>
              </div>
            ) : null}

            {aiStatus.installed_models.length > 0 ? (
              <div className="space-y-1.5">
                <p className="text-[11px] font-medium uppercase tracking-[0.05em] text-fg-muted">
                  Installed local models
                </p>
                <div className="overflow-x-auto rounded-md border border-border">
                  <table className="w-full text-left font-mono text-[12px]">
                    <thead className="border-b border-border bg-surface-subtle text-[10px] uppercase tracking-[0.05em] text-fg-muted">
                      <tr>
                        <th className="px-3 py-1.5 font-medium">Model</th>
                        <th className="px-3 py-1.5 font-medium">Parameters</th>
                        <th className="px-3 py-1.5 font-medium">Quant</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {aiStatus.installed_models.map((m) => (
                        <tr key={m.name}>
                          <td className="px-3 py-2 text-fg">{m.name}</td>
                          <td className="px-3 py-2 text-fg-muted">{m.parameter_size || "—"}</td>
                          <td className="px-3 py-2 text-fg-muted">{m.quantization_level || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : null}

            {aiStatus.last_inference ? (
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3 text-[12px]">
                <span className="text-fg-muted">
                  Last inference: <span className="font-mono text-fg">{aiStatus.last_inference.model_id}</span> ·{" "}
                  {formatRelativeTime(aiStatus.last_inference.created_at)}
                </span>
                <StatusBadge status={aiStatus.last_inference.status} />
              </div>
            ) : (
              <p className="border-t border-border pt-3 text-[12px] text-fg-muted">
                No explanations have been generated yet. Deterministic analysis remains available while the runtime is offline.
              </p>
            )}
          </div>
        ) : null}
      </section>

      {/* Connect GitHub repository */}
      <section className="overflow-hidden rounded-md border border-border bg-surface">
        <div className="border-b border-border bg-surface-subtle px-5 py-3.5">
          <h2 className="text-[14px] font-semibold text-fg">Connect GitHub repository</h2>
          <p className="mt-0.5 text-[12px] text-fg-muted">
            Add a repository to track pushes, diffs, static findings, and CI test runs.
          </p>
        </div>
        <form onSubmit={(e) => void handleConnect(e)} className="space-y-4 p-5">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="gh-owner" className="mb-1 block text-[12px] font-medium text-fg-secondary">
                Owner / Organization
              </label>
              <input
                id="gh-owner"
                required
                value={owner}
                onChange={(e) => setOwner(e.target.value)}
                placeholder="acme-dev"
                className="w-full rounded-md border border-border bg-bg px-2.5 py-1.5 text-[13px] text-fg transition-colors hover:border-border-strong"
              />
            </div>
            <div>
              <label htmlFor="gh-name" className="mb-1 block text-[12px] font-medium text-fg-secondary">
                Repository name
              </label>
              <input
                id="gh-name"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="billing-engine"
                className="w-full rounded-md border border-border bg-bg px-2.5 py-1.5 text-[13px] text-fg transition-colors hover:border-border-strong"
              />
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="gh-branch" className="mb-1 block text-[12px] font-medium text-fg-secondary">
                Default branch
              </label>
              <input
                id="gh-branch"
                value={defaultBranch}
                onChange={(e) => setDefaultBranch(e.target.value)}
                className="w-full rounded-md border border-border bg-bg px-2.5 py-1.5 font-mono text-[13px] text-fg transition-colors hover:border-border-strong"
              />
            </div>
            <label className="mt-6 flex cursor-pointer items-center gap-2 text-[13px] text-fg-secondary">
              <input type="checkbox" checked={syncFromGithub} onChange={(e) => setSyncFromGithub(e.target.checked)} />
              Sync metadata via GitHub API
            </label>
          </div>
          <button
            type="submit"
            disabled={busy}
            className="rounded-md bg-fg px-3.5 py-1.5 text-[12px] font-medium text-bg transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            Connect repository
          </button>
        </form>
      </section>

      {/* Current repo monitoring & danger zone */}
      {selectedRepo ? (
        <section className="overflow-hidden rounded-md border border-border bg-surface">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-surface-subtle px-5 py-3.5">
            <div>
              <h2 className="text-[14px] font-semibold text-fg">{selectedRepo.full_name}</h2>
              <p className="mt-0.5 text-[12px] text-fg-muted">Select which branches trigger analysis on push.</p>
            </div>
            <StatusBadge status={selectedRepo.connection_status} />
          </div>

          <div className="space-y-4 p-5">
            <div className="divide-y divide-border overflow-hidden rounded-md border border-border">
              {selectedRepo.branches.map((b) => (
                <label
                  key={b.id}
                  className="flex cursor-pointer items-center justify-between px-3.5 py-2.5 text-[13px] transition-colors hover:bg-surface-subtle"
                >
                  <span className="font-mono text-[12px] text-fg">
                    {b.name} {b.is_default ? <span className="text-[11px] text-fg-muted">(default)</span> : null}
                  </span>
                  <input
                    type="checkbox"
                    checked={b.monitoring_enabled}
                    disabled={busy}
                    onChange={() => void toggleBranch(b.name, b.monitoring_enabled)}
                  />
                </label>
              ))}
            </div>

            <div className="rounded-md border border-danger/30 bg-danger-bg/40 p-4">
              <h3 className="text-[13px] font-semibold text-danger">Disconnect repository</h3>
              <p className="mt-1 text-[12px] leading-5 text-fg-muted">
                Stops monitoring and ignores future GitHub push events. Existing analysis history remains preserved.
              </p>
              {confirmDisconnect ? (
                <div className="mt-3 flex items-center gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDisconnect()}
                    className="rounded-md bg-danger px-3 py-1.5 text-[12px] font-medium text-white transition-opacity hover:opacity-90"
                  >
                    Confirm disconnect
                  </button>
                  <button
                    type="button"
                    onClick={() => setConfirmDisconnect(false)}
                    className="rounded-md border border-border bg-surface px-3 py-1.5 text-[12px] text-fg-muted transition-colors hover:bg-surface-hover hover:text-fg"
                  >
                    Cancel
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => setConfirmDisconnect(true)}
                  className="mt-3 rounded-md border border-danger/30 bg-surface px-3 py-1.5 text-[12px] font-medium text-danger transition-colors hover:bg-danger-bg"
                >
                  Disconnect {selectedRepo.name}
                </button>
              )}
            </div>
          </div>
        </section>
      ) : null}
    </div>
  );
}
