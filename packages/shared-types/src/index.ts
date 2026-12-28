export type AnalysisStatus = "queued" | "running" | "completed" | "partial" | "failed";

export type FindingCategory =
  | "functional_correctness"
  | "complexity"
  | "duplication"
  | "maintainability"
  | "performance";

export type ReviewStatus = "open" | "confirmed" | "dismissed" | "wont_fix";

export type ConfidenceLevel = "high" | "medium" | "low" | "uncertain";

export type EvidenceBasis = "observed" | "inferred";

export type TestOutcome = "passed" | "failed" | "skipped" | "flaky" | "missing";

export interface Repository {
  id: string;
  provider_repo_id: string;
  owner: string;
  name: string;
  full_name: string;
  default_branch: string;
  monitoring_enabled: boolean;
  connection_status: "connected" | "disconnected" | "error";
  last_synced_at: string | null;
  last_error: string | null;
  analysis_config: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  branch_count?: number;
  open_findings_count?: number;
  latest_analysis?: AnalysisRunSummary | null;
}

export interface Branch {
  id: string;
  repository_id: string;
  name: string;
  head_sha: string | null;
  is_default: boolean;
  monitoring_enabled: boolean;
  updated_at: string;
}

export interface AnalysisRunSummary {
  id: string;
  commit_id: string;
  baseline_commit_id: string | null;
  status: AnalysisStatus;
  analyzer_version: string;
  attempt: number;
  started_at: string | null;
  completed_at: string | null;
  error_summary: string | null;
  findings_count: number;
  created_at: string;
}

export interface ChangedFile {
  path: string;
  status: "added" | "modified" | "renamed" | "deleted";
  previous_path?: string | null;
  additions: number;
  deletions: number;
  patch?: string | null;
}

export interface CommitSummary {
  id: string;
  repository_id: string;
  branch_name: string | null;
  sha: string;
  short_sha: string;
  parent_shas: string[];
  author_name: string;
  author_email: string;
  message: string;
  committed_at: string;
  changed_files_count: number;
  latest_analysis: AnalysisRunSummary | null;
}

export interface FileRevision {
  id: string;
  path: string;
  language: string;
  content_hash: string;
  parse_status: "parsed" | "partial" | "unsupported" | "error";
  parser_engine: string | null;
  error_message: string | null;
}

export interface SymbolRecord {
  id: string;
  file_revision_id: string;
  name: string;
  kind: string;
  start_line: number;
  end_line: number;
  start_col: number;
  end_col: number;
}

export interface Finding {
  id: string;
  analysis_id: string;
  commit_id: string;
  commit_sha?: string | null;
  category: FindingCategory;
  priority: "critical" | "high" | "medium" | "low";
  rule_id: string;
  title: string;
  file_path: string;
  start_line: number;
  end_line: number;
  symbol_name: string | null;
  description: string;
  evidence: string;
  evidence_basis: EvidenceBasis;
  confidence: ConfidenceLevel;
  review_status: ReviewStatus;
  suggested_action: string | null;
  analyzer_name: string;
  analyzer_version: string;
  created_at: string;
}

export interface TestResultRecord {
  id: string;
  test_run_id: string;
  stable_test_id: string;
  outcome: TestOutcome;
  duration_ms: number | null;
  failure_summary: string | null;
}

export interface TestRun {
  id: string;
  commit_id: string;
  provider_run_id: string;
  attempt: number;
  outcome: string;
  environment: Record<string, string>;
  missing_tests: boolean;
  recorded_at: string;
  results: TestResultRecord[];
}

export interface TestTransition {
  stable_test_id: string;
  baseline_outcome: TestOutcome;
  current_outcome: TestOutcome;
  classification: "regression" | "fixed" | "persistent_failure" | "flaky" | "missing" | "skipped" | "uncertain" | "unchanged";
  failure_summary: string | null;
}

export interface Comparison {
  id: string;
  repository_id: string;
  baseline_commit_id: string;
  baseline_sha: string;
  current_commit_id: string;
  current_sha: string;
  environment_compatible: boolean;
  compatibility_notes: string | null;
  result_summary: {
    new_findings: number;
    resolved_findings: number;
    persisted_findings: number;
    regressions: number;
    fixed_tests: number;
    missing_tests: number;
    skipped_tests: number;
    flaky_tests: number;
    uncertain: boolean;
    finding_changes?: Array<{ status: string; rule_id: string; file_path: string; title: string; finding_id?: string }>;
    test_transitions?: TestTransition[];
  };
  created_at: string;
}

export interface OriginCandidate {
  id: string;
  finding_id: string | null;
  comparison_id: string | null;
  candidate_commit_id: string;
  candidate_sha: string;
  candidate_message: string;
  file_path: string | null;
  symbol_name: string | null;
  rank: number;
  confidence: ConfidenceLevel;
  evidence: string;
  explanation: string;
  validation_status: "unvalidated" | "confirmed" | "dismissed";
  created_at: string;
}

export interface Explanation {
  id: string;
  analysis_id: string;
  finding_id: string | null;
  model_id: string;
  prompt_version: string;
  status: "completed" | "unavailable" | "failed" | "fallback";
  evidence_references: Array<{ type: string; id: string; label: string; verified: boolean }>;
  content: {
    summary: string;
    observations: string[];
    hypotheses: string[];
    suggested_actions: string[];
    confidence: ConfidenceLevel;
    uncertainty: string;
    limitations: string[];
  };
  token_usage: Record<string, number>;
  error_message: string | null;
  created_at: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    details?: unknown;
  };
}
