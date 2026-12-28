export interface BugifyRepository {
  id: string;
  full_name: string;
  default_branch: string;
  connection_status: string;
}

export interface BugifyFinding {
  id: string;
  commit_id: string;
  commit_sha: string | null;
  category: string;
  priority: string;
  rule_id: string;
  title: string;
  file_path: string;
  start_line: number;
  end_line: number;
  description: string;
  evidence: string;
  evidence_basis: string;
  confidence: string;
  review_status: string;
  suggested_action: string | null;
}

export interface BugifyComparison {
  id: string;
  baseline_sha: string;
  current_sha: string;
  environment_compatible: boolean;
  compatibility_notes: string | null;
  result_summary: {
    regressions: number;
    missing_tests: number;
    uncertain: boolean;
    test_transitions?: Array<{
      stable_test_id: string;
      baseline_outcome: string;
      current_outcome: string;
      classification: string;
    }>;
  };
}

export interface BugifyExplanation {
  status: string;
  model_id: string;
  content: {
    summary: string;
    observations: string[];
    hypotheses: string[];
    suggested_actions: string[];
    uncertainty: string;
    limitations: string[];
  };
}

export class BugifyApiClient {
  constructor(
    private readonly apiUrl: string,
    private readonly apiKey: string = ""
  ) {}

  private async request<T>(path: string): Promise<T> {
    const base = this.apiUrl.replace(/\/$/, "");
    const headers: Record<string, string> = { Accept: "application/json" };
    if (this.apiKey) {
      headers["X-API-Key"] = this.apiKey;
    }
    const res = await fetch(`${base}${path}`, { headers });
    if (!res.ok) {
      throw new Error(`Bugify API returned HTTP ${res.status} for ${path}`);
    }
    return (await res.json()) as T;
  }

  async listRepositories(): Promise<BugifyRepository[]> {
    const data = await this.request<{ items: BugifyRepository[] }>("/v1/repositories?page_size=100");
    return data.items;
  }

  async listFindings(repositoryId: string): Promise<BugifyFinding[]> {
    const data = await this.request<{ items: BugifyFinding[] }>(
      `/v1/repositories/${encodeURIComponent(repositoryId)}/findings?page_size=100`
    );
    return data.items;
  }

  async listRegressions(repositoryId: string): Promise<BugifyComparison[]> {
    return this.request<BugifyComparison[]>(
      `/v1/repositories/${encodeURIComponent(repositoryId)}/regressions`
    );
  }

  async getFindingExplanation(findingId: string): Promise<BugifyExplanation> {
    return this.request<BugifyExplanation>(
      `/v1/findings/${encodeURIComponent(findingId)}/explanation`
    );
  }

  async getAiStatus(): Promise<{ status: string; provider: string; configured_model: string; message: string; guidance?: string | null }> {
    return this.request("/v1/ai/status");
  }
}
