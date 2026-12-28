import type {
  AiRuntimeStatus,
  CommitDetail,
  CommitSummary,
  Comparison,
  Explanation,
  Finding,
  OriginCandidate,
  Paginated,
  ReportData,
  Repository,
} from "./types";

const BASE_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
const DEFAULT_KEY = process.env.NEXT_PUBLIC_DEFAULT_API_KEY || "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (DEFAULT_KEY && !headers.Authorization && !headers["X-API-Key"]) {
    headers["X-API-Key"] = DEFAULT_KEY;
  }
  const res = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.error?.message) message = data.error.message;
    } catch {
      // keep default
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export const api = {
  baseUrl: BASE_URL,
  listRepositories: () => request<Paginated<Repository>>("/v1/repositories?page_size=100"),
  connectRepository: (body: { owner: string; name: string; default_branch: string; sync_from_github?: boolean }) =>
    request<Repository>("/v1/repositories/connect", { method: "POST", body: JSON.stringify(body) }),
  updateRepository: (id: string, body: Record<string, unknown>) =>
    request<Repository>(`/v1/repositories/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  disconnectRepository: (id: string) =>
    request<Repository>(`/v1/repositories/${id}`, { method: "DELETE" }),
  listCommits: (repoId: string, params?: { branch?: string; q?: string; page?: number; page_size?: number }) => {
    const sp = new URLSearchParams();
    if (params?.branch) sp.set("branch", params.branch);
    if (params?.q) sp.set("q", params.q);
    if (params?.page) sp.set("page", String(params.page));
    if (params?.page_size) sp.set("page_size", String(params.page_size));
    const qs = sp.toString();
    return request<Paginated<CommitSummary>>(`/v1/repositories/${repoId}/commits${qs ? `?${qs}` : ""}`);
  },
  getCommit: (commitId: string) => request<CommitDetail>(`/v1/commits/${commitId}`),
  triggerAnalysis: (commitId: string, force = true) =>
    request<{ analysis_id: string; status: string }>(`/v1/commits/${commitId}/analyses`, {
      method: "POST",
      body: JSON.stringify({ force }),
    }),
  listFindings: (
    repoId: string,
    params?: { branch?: string; category?: string; priority?: string; confidence?: string; review_status?: string }
  ) => {
    const sp = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v) sp.set(k, v);
    });
    const qs = sp.toString();
    return request<Paginated<Finding>>(`/v1/repositories/${repoId}/findings${qs ? `?${qs}` : ""}`);
  },
  getFindingDetail: (findingId: string) =>
    request<{ finding: Finding; origin_candidates: OriginCandidate[]; feedback: Array<{ id: string; disposition: string; note: string | null; user_ref: string; created_at: string }> }>(`/v1/findings/${findingId}`),
  reviewFinding: (findingId: string, disposition: string, note?: string) =>
    request<Finding>(`/v1/findings/${findingId}/review`, {
      method: "PATCH",
      body: JSON.stringify({ disposition, note }),
    }),
  getFindingExplanation: (findingId: string) => request<Explanation>(`/v1/findings/${findingId}/explanation`),
  listRegressions: (repoId: string) => request<Comparison[]>(`/v1/repositories/${repoId}/regressions`),
  compareCommits: (baselineId: string, currentId: string) =>
    request<Comparison>(`/v1/comparisons?baseline_commit_id=${baselineId}&current_commit_id=${currentId}`),
  validateOrigin: (candidateId: string, validation_status: "confirmed" | "dismissed" | "unvalidated") =>
    request<OriginCandidate>(`/v1/origin-candidates/${candidateId}`, {
      method: "PATCH",
      body: JSON.stringify({ validation_status }),
    }),
  getAiStatus: () => request<AiRuntimeStatus>("/v1/ai/status"),
  getReport: (repoId: string, params?: { branch?: string; contributor?: string; period_start?: string; period_end?: string }) => {
    const sp = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v) sp.set(k, v);
    });
    const qs = sp.toString();
    return request<ReportData>(`/v1/repositories/${repoId}/reports${qs ? `?${qs}` : ""}`);
  },
};

export function formatRelativeTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  const diffSec = Math.floor((Date.now() - date.getTime()) / 1000);
  if (diffSec < 60) return "just now";
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`;
  return date.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}
