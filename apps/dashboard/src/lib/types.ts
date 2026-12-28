export type AnalysisStatus = "queued" | "running" | "completed" | "partial" | "failed";

export interface BranchItem {
  id: string;
  repository_id: string;
  name: string;
  head_sha: string | null;
  is_default: boolean;
  monitoring_enabled: boolean;
  updated_at: string;
}

export interface AnalysisRun {
  id: string;
  commit_id: string;
  baseline_commit_id: string | null;
  status: AnalysisStatus;
  analyzer_version: string;
  attempt: number;
  retry_count: number;
  stage: string | null;
  partial_notes: string[];
  error_summary: string | null;
  duration_ms: number | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  findings_count: number;
}

export interface Repository {
  id: string;
  provider: string;
  provider_repo_id: string;
  owner: string;
  name: string;
  full_name: string;
  default_branch: string;
  monitoring_enabled: boolean;
  connection_status: string;
  last_synced_at: string | null;
  last_error: string | null;
  analysis_config: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  branch_count: number;
  open_findings_count: number;
  latest_analysis: AnalysisRun | null;
  branches: BranchItem[];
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
  latest_analysis: AnalysisRun | null;
}

export interface SymbolItem {
  id: string;
  file_revision_id: string;
  name: string;
  kind: string;
  start_line: number;
  end_line: number;
  signature: string | null;
}

export interface FileRevision {
  id: string;
  path: string;
  change_status: string;
  previous_path: string | null;
  language: string;
  content_hash: string;
  additions: number;
  deletions: number;
  patch: string | null;
  parse_status: string;
  parser_engine: string | null;
  error_message: string | null;
  symbols: SymbolItem[];
}

export interface Finding {
  id: string;
  analysis_id: string;
  commit_id: string;
  commit_sha: string | null;
  repository_id: string;
  category: string;
  priority: string;
  rule_id: string;
  title: string;
  file_path: string;
  start_line: number;
  end_line: number;
  symbol_name: string | null;
  description: string;
  evidence: string;
  evidence_basis: string;
  confidence: string;
  review_status: string;
  suggested_action: string | null;
  analyzer_name: string;
  analyzer_version: string;
  created_at: string;
}

export interface TestResultItem {
  id: string;
  test_run_id: string;
  stable_test_id: string;
  outcome: string;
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
  results: TestResultItem[];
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
  confidence: string;
  evidence: string;
  explanation: string;
  validation_status: string;
  created_at: string;
}

export interface FileDiffItem {
  path: string;
  status: string;
  language: string;
  baseline_hash: string | null;
  current_hash: string | null;
  baseline_content: string | null;
  current_content: string | null;
  patch: string | null;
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
    finding_changes?: Array<{ status: string; rule_id: string; file_path: string; title: string; start_line?: number; finding_id?: string }>;
    test_transitions?: Array<{
      stable_test_id: string;
      baseline_outcome: string;
      current_outcome: string;
      classification: string;
      failure_summary: string | null;
    }>;
  };
  file_diffs?: FileDiffItem[];
  origin_candidates: OriginCandidate[];
  created_at: string;
}

export interface Explanation {
  id: string;
  analysis_id: string;
  finding_id: string | null;
  model_id: string;
  prompt_version: string;
  status: string;
  evidence_references: Array<{ type: string; id: string; label: string; verified: boolean }>;
  content: {
    summary: string;
    observations: string[];
    hypotheses: string[];
    suggested_actions: string[];
    confidence: string;
    uncertainty: string;
    limitations: string[];
  };
  token_usage: Record<string, number>;
  error_message: string | null;
  created_at: string;
}

export interface CommitDetail extends CommitSummary {
  changed_files: Array<{ path: string; status: string; additions: number; deletions: number; patch?: string | null }>;
  file_revisions: FileRevision[];
  analyses: AnalysisRun[];
  test_runs: TestRun[];
  findings: Finding[];
  explanation: Explanation | null;
}

export interface ReportData {
  repository_id: string;
  repository_name: string;
  period_start: string | null;
  period_end: string | null;
  branch: string | null;
  contributor: string | null;
  total_commits: number;
  total_analyses: number;
  completed_analyses: number;
  partial_analyses: number;
  failed_analyses: number;
  findings_by_category: Record<string, number>;
  findings_by_status: Record<string, number>;
  recurring_findings: Array<{
    rule_id: string;
    category: string;
    title: string;
    occurrences: number;
    affected_files: string[];
    sample_finding_id: string;
    sample_commit_id: string;
  }>;
  regression_history: Array<{
    comparison_id: string;
    baseline_commit_id: string;
    baseline_sha: string;
    current_commit_id: string;
    current_sha: string;
    regressions: number;
    fixed_tests: number;
    missing_tests: number;
    uncertain: boolean;
    created_at: string;
  }>;
  quality_trends: Array<{ date: string; commits: number; findings: number }>;
  metric_deltas: { findings_delta_measured: number | null; start_date?: string; end_date?: string; basis: string };
  suggestions: Array<{
    title: string;
    rationale: string;
    expected_benefit: string;
    impact_basis: string;
    evidence_ref: { rule_id: string; finding_id: string; commit_id: string };
  }>;
  methodology_notes: string[];
}

export interface AiRuntimeStatus {
  status: "available" | "model_missing" | "unavailable" | "misconfigured";
  provider: string;
  base_url: string;
  configured_model: string;
  model_available: boolean;
  installed_models: Array<{
    name: string;
    size_bytes?: number | null;
    parameter_size?: string | null;
    quantization_level?: string | null;
    family?: string | null;
  }>;
  loaded_models: string[];
  max_concurrency: number;
  message: string;
  guidance: string | null;
  last_inference: {
    id: string;
    status: string;
    model_id: string;
    error_message: string | null;
    created_at: string;
  } | null;
}

export interface Paginated<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}
