"use client";

import React from "react";
import { AlertCircle, CheckCircle2, Clock, Loader2, MinusCircle, XCircle } from "lucide-react";

const STATUS_MAP: Record<string, { label: string; className: string; icon?: React.ReactNode; dot?: string }> = {
  completed: { label: "Completed", className: "bg-success-bg text-success border-success/25", icon: <CheckCircle2 className="h-3 w-3 shrink-0" aria-hidden="true" /> },
  passed: { label: "Passed", className: "bg-success-bg text-success border-success/25", icon: <CheckCircle2 className="h-3 w-3 shrink-0" aria-hidden="true" /> },
  fixed: { label: "Fixed", className: "bg-success-bg text-success border-success/25", icon: <CheckCircle2 className="h-3 w-3 shrink-0" aria-hidden="true" /> },
  confirmed: { label: "Confirmed", className: "bg-success-bg text-success border-success/25", icon: <CheckCircle2 className="h-3 w-3 shrink-0" aria-hidden="true" /> },
  connected: { label: "Connected", className: "bg-success-bg text-success border-success/25", dot: "bg-success" },
  parsed: { label: "Parsed", className: "bg-success-bg text-success border-success/25", dot: "bg-success" },
  partial: { label: "Partial", className: "bg-warning-bg text-warning border-warning/25", icon: <AlertCircle className="h-3 w-3 shrink-0" aria-hidden="true" /> },
  uncertain: { label: "Uncertain", className: "bg-warning-bg text-warning border-warning/25", icon: <AlertCircle className="h-3 w-3 shrink-0" aria-hidden="true" /> },
  flaky: { label: "Flaky", className: "bg-warning-bg text-warning border-warning/25", dot: "bg-warning" },
  medium: { label: "Medium", className: "bg-warning-bg text-warning border-warning/25", dot: "bg-warning" },
  inferred: { label: "Inferred", className: "bg-warning-bg text-warning border-warning/25", dot: "bg-warning" },
  modified: { label: "Modified", className: "bg-warning-bg text-warning border-warning/25", dot: "bg-warning" },
  added: { label: "Added", className: "bg-success-bg text-success border-success/25", dot: "bg-success" },
  deleted: { label: "Deleted", className: "bg-danger-bg text-danger border-danger/25", dot: "bg-danger" },
  failed: { label: "Failed", className: "bg-danger-bg text-danger border-danger/25", icon: <XCircle className="h-3 w-3 shrink-0" aria-hidden="true" /> },
  regression: { label: "Regression", className: "bg-danger-bg text-danger border-danger/25", icon: <XCircle className="h-3 w-3 shrink-0" aria-hidden="true" /> },
  critical: { label: "Critical", className: "bg-danger-bg text-danger border-danger/25", icon: <XCircle className="h-3 w-3 shrink-0" aria-hidden="true" /> },
  high: { label: "High", className: "bg-danger-bg text-danger border-danger/25", dot: "bg-danger" },
  disconnected: { label: "Disconnected", className: "bg-danger-bg text-danger border-danger/25", dot: "bg-danger" },
  running: { label: "Running", className: "bg-surface-subtle text-accent border-accent/30", icon: <Loader2 className="h-3 w-3 shrink-0 animate-spin" aria-hidden="true" /> },
  queued: { label: "Queued", className: "bg-surface-subtle text-fg-muted border-border", icon: <Clock className="h-3 w-3 shrink-0" aria-hidden="true" /> },
  skipped: { label: "Skipped", className: "bg-surface-subtle text-fg-muted border-border", icon: <MinusCircle className="h-3 w-3 shrink-0" aria-hidden="true" /> },
  missing: { label: "Missing", className: "bg-surface-subtle text-fg-muted border-border", icon: <MinusCircle className="h-3 w-3 shrink-0" aria-hidden="true" /> },
  unsupported: { label: "Unsupported", className: "bg-surface-subtle text-fg-muted border-border" },
  open: { label: "Open", className: "bg-surface-subtle text-fg-secondary border-border-strong/70", dot: "bg-fg-muted" },
  observed: { label: "Observed", className: "bg-surface-subtle text-fg-secondary border-border" },
  dismissed: { label: "Dismissed", className: "bg-surface-subtle text-fg-muted border-border" },
  unavailable: { label: "Unavailable", className: "bg-surface-subtle text-fg-muted border-border" },
  low: { label: "Low", className: "bg-surface-subtle text-fg-muted border-border", dot: "bg-fg-muted/60" },
  unchanged: { label: "Unchanged", className: "bg-surface-subtle text-fg-muted border-border" },
  unvalidated: { label: "Unvalidated", className: "bg-surface-subtle text-fg-muted border-border" },
};

export function StatusBadge({ status, labelOverride }: { status: string; labelOverride?: string }) {
  const key = status.toLowerCase();
  const cfg = STATUS_MAP[key] || {
    label: status.replaceAll("_", " "),
    className: "bg-surface-subtle text-fg-muted border-border",
  };
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded border px-1.5 py-0.5 text-[11px] font-medium leading-[14px] ${cfg.className}`}
    >
      {cfg.icon}
      {!cfg.icon && cfg.dot ? <span className={`h-1.5 w-1.5 rounded-full ${cfg.dot}`} aria-hidden="true" /> : null}
      <span>{labelOverride || cfg.label}</span>
    </span>
  );
}
