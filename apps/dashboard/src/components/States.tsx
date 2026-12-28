"use client";

import React from "react";
import { AlertCircle, AlertTriangle, Inbox, RefreshCw } from "lucide-react";

export function LoadingRows({ count = 4 }: { count?: number }) {
  return (
    <div
      className="divide-y divide-border overflow-hidden rounded-md border border-border bg-surface"
      aria-busy="true"
      aria-label="Loading"
    >
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="flex items-center justify-between gap-4 px-4 py-3">
          <div className="w-full max-w-sm space-y-1.5">
            <div className="h-3.5 w-3/4 animate-pulse rounded bg-surface-hover" />
            <div className="h-3 w-1/2 animate-pulse rounded bg-surface-subtle" />
          </div>
          <div className="h-5 w-16 shrink-0 animate-pulse rounded bg-surface-hover" />
        </div>
      ))}
    </div>
  );
}

export function LoadingMetricStrip() {
  return (
    <div
      className="grid grid-cols-2 divide-x divide-y divide-border overflow-hidden rounded-md border border-border bg-surface md:grid-cols-4 md:divide-y-0"
      aria-busy="true"
      aria-label="Loading metrics"
    >
      {Array.from({ length: 4 }).map((_, i) => (
        <div key={i} className="space-y-2 p-4">
          <div className="h-3 w-20 animate-pulse rounded bg-surface-hover" />
          <div className="h-6 w-12 animate-pulse rounded bg-surface-hover" />
        </div>
      ))}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-md border border-dashed border-border-strong/70 bg-surface-subtle px-6 py-10 text-center">
      <div className="mb-3 flex h-8 w-8 items-center justify-center rounded-md border border-border bg-surface text-fg-muted">
        <Inbox className="h-4 w-4" aria-hidden="true" />
      </div>
      <p className="text-[13px] font-medium text-fg">{title}</p>
      <p className="mt-1 max-w-md text-[12px] leading-5 text-fg-muted">{description}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-start justify-between gap-4 rounded-md border border-danger/30 bg-danger-bg px-4 py-3 text-[13px] text-danger"
    >
      <div className="flex items-start gap-2.5">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <div>
          <p className="font-medium">Unable to load data</p>
          <p className="mt-0.5 text-[12px] leading-5 opacity-90">{message}</p>
        </div>
      </div>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-danger/30 bg-surface px-2.5 py-1 text-[12px] font-medium text-danger transition-colors hover:bg-surface-hover"
        >
          <RefreshCw className="h-3 w-3" aria-hidden="true" />
          Retry
        </button>
      ) : null}
    </div>
  );
}

export function PartialBanner({
  title = "Partial results",
  notes,
}: {
  title?: string;
  notes: string[];
}) {
  if (notes.length === 0) return null;
  return (
    <div
      role="status"
      className="flex items-start gap-2.5 rounded-md border border-warning/30 bg-warning-bg px-4 py-2.5 text-[12px] leading-5 text-warning"
    >
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div className="min-w-0">
        <span className="font-medium">{title}: </span>
        <span>{notes.join(" · ")}</span>
      </div>
    </div>
  );
}
