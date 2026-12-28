import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { StatusBadge } from "@/components/StatusBadge";
import { EmptyState, ErrorState, LoadingRows, PartialBanner } from "@/components/States";
import { CodeDiffViewer } from "@/components/CodeDiffViewer";
import { PageHeader } from "@/components/PageHeader";

vi.mock("next/link", () => ({
  default: ({ href, children, ...props }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

describe("StatusBadge", () => {
  it("renders human-readable labels for analysis and finding states", () => {
    render(
      <div>
        <StatusBadge status="completed" />
        <StatusBadge status="partial" />
        <StatusBadge status="regression" />
        <StatusBadge status="uncertain" />
        <StatusBadge status="unavailable" labelOverride="AI unavailable" />
      </div>
    );
    expect(screen.getByText("Completed")).toBeInTheDocument();
    expect(screen.getByText("Partial")).toBeInTheDocument();
    expect(screen.getByText("Regression")).toBeInTheDocument();
    expect(screen.getByText("Uncertain")).toBeInTheDocument();
    expect(screen.getByText("AI unavailable")).toBeInTheDocument();
  });
});

describe("State components", () => {
  it("renders loading skeletons with busy aria attribute", () => {
    render(<LoadingRows count={3} />);
    expect(screen.getByLabelText("Loading")).toHaveAttribute("aria-busy", "true");
  });

  it("renders empty state title, description, and action", () => {
    render(
      <EmptyState
        title="No repository connected"
        description="Connect a GitHub repository in Settings."
        action={<button type="button">Connect</button>}
      />
    );
    expect(screen.getByText("No repository connected")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Connect" })).toBeInTheDocument();
  });

  it("renders error alert and invokes retry handler", () => {
    const onRetry = vi.fn();
    render(<ErrorState message="Backend offline" onRetry={onRetry} />);
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByText("Backend offline")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("renders partial results banner with notes", () => {
    render(<PartialBanner title="Partial analysis" notes={["2 unsupported files", "env mismatch"]} />);
    expect(screen.getByRole("status")).toBeInTheDocument();
    expect(screen.getByText(/2 unsupported files/)).toBeInTheDocument();
  });
});

describe("Shared UI primitives", () => {
  it("renders PageHeader title, description, and actions", () => {
    render(
      <PageHeader
        title="Commits"
        description="Repository history"
        actions={<button type="button">Refresh</button>}
      />
    );
    expect(screen.getByRole("heading", { level: 1, name: "Commits" })).toBeInTheDocument();
    expect(screen.getByText("Repository history")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Refresh" })).toBeInTheDocument();
  });

  it("toggles CodeDiffViewer between Split and Unified modes", () => {
    render(
      <CodeDiffViewer
        diff={{
          path: "src/app.py",
          status: "modified",
          language: "python",
          baseline_content: "return 1",
          current_content: "return 2",
          patch: "@@ -1 +1 @@\n-return 1\n+return 2",
        }}
      />
    );
    const splitBtn = screen.getByRole("button", { name: "Split" });
    const unifiedBtn = screen.getByRole("button", { name: "Unified" });
    expect(splitBtn).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(unifiedBtn);
    expect(unifiedBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("-return 1")).toBeInTheDocument();
    expect(screen.getByText("+return 2")).toBeInTheDocument();
  });

  it("aligns inserted lines in Split view without shifting following context", () => {
    const { container } = render(
      <CodeDiffViewer
        diff={{
          path: "src/shift.py",
          status: "modified",
          language: "python",
          baseline_content: "a = 1\nb = 2",
          current_content: "header = 0\na = 1\nb = 2",
          patch: "@@ -1,2 +1,3 @@\n+header = 0\n a = 1\n b = 2",
        }}
      />
    );
    expect(container.querySelectorAll(".bg-diff-del-bg")).toHaveLength(0);
    expect(container.querySelectorAll(".bg-diff-add-bg")).toHaveLength(1);
    expect(screen.getAllByText("a = 1")).toHaveLength(2);
  });
});
