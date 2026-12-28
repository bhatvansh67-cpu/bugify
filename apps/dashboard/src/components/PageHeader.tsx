"use client";

import React from "react";

export function PageHeader({
  title,
  description,
  meta,
  actions,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  meta?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-4 border-b border-border pb-4">
      <div className="min-w-0 space-y-1">
        <h1 className="text-[22px] font-semibold leading-7 tracking-[-0.02em] text-fg">{title}</h1>
        {description ? <p className="max-w-2xl text-[13px] leading-5 text-fg-muted">{description}</p> : null}
        {meta ? <div className="flex flex-wrap items-center gap-2 pt-0.5 text-[12px] text-fg-muted">{meta}</div> : null}
      </div>
      {actions ? <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}
