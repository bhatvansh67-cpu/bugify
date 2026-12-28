"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  AlertCircle,
  BarChart3,
  FileDiff,
  GitBranch,
  GitCommitHorizontal,
  GitCompareArrows,
  LayoutDashboard,
  Menu,
  Moon,
  Settings,
  Sun,
  X,
} from "lucide-react";
import { useRepo } from "./RepoContext";

const NAV_GROUPS = [
  {
    label: "Workspace",
    items: [
      { href: "/", label: "Overview", icon: LayoutDashboard },
      { href: "/commits", label: "Commits", icon: GitCommitHorizontal },
      { href: "/findings", label: "Findings", icon: AlertCircle },
    ],
  },
  {
    label: "Investigation",
    items: [
      { href: "/regressions", label: "Regressions", icon: GitCompareArrows },
      { href: "/compare", label: "Compare", icon: FileDiff },
      { href: "/reports", label: "Reports", icon: BarChart3 },
    ],
  },
];

const ALL_NAV_ITEMS = [
  ...NAV_GROUPS.flatMap((g) => g.items),
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { repositories, selectedRepo, selectedBranch, setSelectedRepoId, setSelectedBranch } = useRepo();
  const [dark, setDark] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);

  useEffect(() => {
    const saved = typeof window !== "undefined" ? window.localStorage.getItem("bugify_theme") : null;
    const isDark = saved === "dark" || (!saved && window.matchMedia?.("(prefers-color-scheme: dark)").matches);
    setDark(isDark);
    document.documentElement.classList.toggle("dark", isDark);
  }, []);

  useEffect(() => {
    if (!drawerOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDrawerOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [drawerOpen]);

  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle("dark", next);
    window.localStorage.setItem("bugify_theme", next ? "dark" : "light");
  };

  const isRouteActive = (href: string) => (href === "/" ? pathname === "/" : pathname.startsWith(href));
  const activeNav = ALL_NAV_ITEMS.find((n) => isRouteActive(n.href));
  const isConnected = selectedRepo?.connection_status === "connected";

  const sidebarContent = (
    <div className="flex h-full flex-col bg-surface">
      <div className="flex h-12 items-center justify-between border-b border-border px-3.5">
        <Link
          href="/"
          className="flex items-center gap-2 text-[13px] font-semibold tracking-[-0.01em] text-fg"
          onClick={() => setDrawerOpen(false)}
        >
          <span className="flex h-5 w-5 items-center justify-center rounded-[5px] bg-fg font-mono text-[11px] font-bold text-bg">
            B
          </span>
          Bugify
        </Link>
        <button
          type="button"
          className="rounded p-1 text-fg-muted transition-colors hover:bg-surface-hover hover:text-fg md:hidden"
          onClick={() => setDrawerOpen(false)}
          aria-label="Close navigation"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      {/* Repository & Branch context selectors */}
      <div className="space-y-2 border-b border-border p-3">
        <div>
          <label
            htmlFor="repo-select"
            className="mb-1 block text-[10px] font-medium uppercase tracking-[0.06em] text-fg-muted"
          >
            Repository
          </label>
          <select
            id="repo-select"
            value={selectedRepo?.id || ""}
            onChange={(e) => setSelectedRepoId(e.target.value)}
            className="w-full rounded-md border border-border bg-bg px-2 py-1.5 text-[12px] font-medium text-fg transition-colors hover:border-border-strong disabled:opacity-50"
            disabled={repositories.length === 0}
          >
            {repositories.length === 0 ? (
              <option value="">No repositories</option>
            ) : (
              repositories.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.full_name}
                </option>
              ))
            )}
          </select>
        </div>
        {selectedRepo ? (
          <div>
            <label
              htmlFor="branch-select"
              className="mb-1 flex items-center gap-1 text-[10px] font-medium uppercase tracking-[0.06em] text-fg-muted"
            >
              <GitBranch className="h-3 w-3" aria-hidden="true" />
              Branch
            </label>
            <select
              id="branch-select"
              value={selectedBranch}
              onChange={(e) => setSelectedBranch(e.target.value)}
              className="w-full rounded-md border border-border bg-bg px-2 py-1.5 font-mono text-[12px] text-fg transition-colors hover:border-border-strong"
            >
              <option value="">All branches</option>
              {selectedRepo.branches.map((b) => (
                <option key={b.id} value={b.name}>
                  {b.name}
                </option>
              ))}
            </select>
          </div>
        ) : null}
      </div>

      {/* Grouped Navigation */}
      <nav aria-label="Primary navigation" className="flex-1 space-y-5 overflow-y-auto px-2 py-3">
        {NAV_GROUPS.map((group) => (
          <div key={group.label}>
            <p className="mb-1 px-2 text-[10px] font-medium uppercase tracking-[0.06em] text-fg-muted">
              {group.label}
            </p>
            <div className="space-y-0.5">
              {group.items.map(({ href, label, icon: Icon }) => {
                const active = isRouteActive(href);
                return (
                  <Link
                    key={href}
                    href={href}
                    onClick={() => setDrawerOpen(false)}
                    className={`relative flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] font-medium transition-colors duration-150 ${
                      active
                        ? "bg-surface-hover text-fg"
                        : "text-fg-muted hover:bg-surface-subtle hover:text-fg"
                    }`}
                    aria-current={active ? "page" : undefined}
                  >
                    {active ? (
                      <span
                        className="absolute left-0 top-1.5 bottom-1.5 w-[2px] rounded-full bg-fg"
                        aria-hidden="true"
                      />
                    ) : null}
                    <Icon className={`h-4 w-4 shrink-0 ${active ? "text-fg" : "text-fg-muted"}`} aria-hidden="true" />
                    <span className="truncate">{label}</span>
                    {label === "Findings" && selectedRepo && selectedRepo.open_findings_count > 0 ? (
                      <span className="tabular-nums ml-auto rounded border border-border bg-bg px-1.5 py-0.5 font-mono text-[10px] font-medium leading-none text-fg-secondary">
                        {selectedRepo.open_findings_count}
                      </span>
                    ) : null}
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      {/* Bottom Settings + Theme Toggle */}
      <div className="space-y-2 border-t border-border p-2">
        <Link
          href="/settings"
          onClick={() => setDrawerOpen(false)}
          className={`relative flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] font-medium transition-colors duration-150 ${
            isRouteActive("/settings")
              ? "bg-surface-hover text-fg"
              : "text-fg-muted hover:bg-surface-subtle hover:text-fg"
          }`}
          aria-current={isRouteActive("/settings") ? "page" : undefined}
        >
          {isRouteActive("/settings") ? (
            <span className="absolute left-0 top-1.5 bottom-1.5 w-[2px] rounded-full bg-fg" aria-hidden="true" />
          ) : null}
          <Settings className="h-4 w-4 shrink-0" aria-hidden="true" />
          Settings
        </Link>

        <div className="flex items-center justify-between px-2.5 pt-1 text-[11px] text-fg-muted">
          <span className="font-mono">API v1 · local</span>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
            className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-border bg-bg text-fg-muted transition-colors hover:border-border-strong hover:text-fg"
          >
            {dark ? <Sun className="h-3.5 w-3.5" aria-hidden="true" /> : <Moon className="h-3.5 w-3.5" aria-hidden="true" />}
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-bg text-fg">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[60] focus:rounded-md focus:border focus:border-border focus:bg-surface focus:px-3 focus:py-1.5 focus:text-[13px] focus:font-medium focus:text-fg"
      >
        Skip to main content
      </a>

      {/* Desktop persistent sidebar (232px) */}
      <aside className="hidden w-[232px] shrink-0 border-r border-border md:sticky md:top-0 md:block md:h-screen">
        {sidebarContent}
      </aside>

      {/* Mobile drawer */}
      {drawerOpen ? (
        <div className="fixed inset-0 z-50 flex md:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu">
          <div className="fixed inset-0 bg-black/45" onClick={() => setDrawerOpen(false)} />
          <aside className="relative z-10 h-full w-[260px] border-r border-border">{sidebarContent}</aside>
        </div>
      ) : null}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-12 items-center justify-between gap-4 border-b border-border bg-bg/95 px-4 backdrop-blur md:px-6">
          <div className="flex min-w-0 items-center gap-2 text-[13px]">
            <button
              type="button"
              className="rounded p-1 text-fg-muted transition-colors hover:bg-surface-hover hover:text-fg md:hidden"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="h-4 w-4" aria-hidden="true" />
            </button>
            <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-fg-muted">
              <span className="truncate">{selectedRepo ? selectedRepo.full_name : "Workspace"}</span>
              {selectedBranch ? (
                <>
                  <span aria-hidden="true" className="opacity-50">/</span>
                  <span className="truncate font-mono text-[12px] text-fg-secondary">{selectedBranch}</span>
                </>
              ) : null}
              <span aria-hidden="true" className="opacity-50">/</span>
              <span className="font-medium text-fg">{activeNav?.label || "Detail"}</span>
            </nav>
          </div>
          {selectedRepo ? (
            <div className="hidden items-center gap-1.5 rounded-full border border-border bg-surface-subtle px-2.5 py-0.5 font-mono text-[11px] text-fg-muted sm:inline-flex">
              <span
                className={`h-1.5 w-1.5 rounded-full ${isConnected ? "bg-success" : "bg-danger"}`}
                aria-hidden="true"
              />
              <span>{isConnected ? "monitoring" : "disconnected"}</span>
            </div>
          ) : null}
        </header>

        <main id="main-content" className="mx-auto w-full max-w-[1200px] flex-1 px-4 py-6 md:px-6">
          {children}
        </main>
      </div>
    </div>
  );
}
