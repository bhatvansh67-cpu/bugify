from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


AnalysisStatus = Literal["queued", "running", "completed", "partial", "failed"]
FindingCategory = Literal[
    "functional_correctness",
    "complexity",
    "duplication",
    "maintainability",
    "performance",
]
PriorityLevel = Literal["critical", "high", "medium", "low"]
ConfidenceLevel = Literal["high", "medium", "low", "uncertain"]
EvidenceBasis = Literal["observed", "inferred"]
ReviewStatus = Literal["open", "confirmed", "dismissed", "wont_fix"]
TestOutcome = Literal["passed", "failed", "skipped", "flaky"]
ValidationStatus = Literal["unvalidated", "confirmed", "dismissed"]


class PaginatedResponse(BaseModel):
    items: list[Any]
    total: int
    page: int
    page_size: int


class RepositoryConnectRequest(BaseModel):
    owner: str = Field(..., min_length=1, max_length=255)
    name: str = Field(..., min_length=1, max_length=255)
    provider_repo_id: str | None = None
    installation_id: str | None = None
    default_branch: str = "main"
    monitored_branches: list[str] | None = None
    sync_from_github: bool = False


class RepositoryUpdateRequest(BaseModel):
    monitoring_enabled: bool | None = None
    default_branch: str | None = None
    monitored_branches: list[str] | None = None
    analysis_config: dict[str, Any] | None = None


class AnalysisRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    commit_id: str
    baseline_commit_id: str | None = None
    status: str
    analyzer_version: str
    attempt: int
    retry_count: int = 0
    stage: str | None = None
    partial_notes: list[str] = Field(default_factory=list)
    error_summary: str | None = None
    duration_ms: int | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    findings_count: int = 0


class BranchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    repository_id: str
    name: str
    head_sha: str | None = None
    is_default: bool
    monitoring_enabled: bool
    updated_at: datetime


class RepositoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    provider: str
    provider_repo_id: str
    owner: str
    name: str
    full_name: str
    default_branch: str
    monitoring_enabled: bool
    connection_status: str
    last_synced_at: datetime | None = None
    last_error: str | None = None
    analysis_config: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    branch_count: int = 0
    open_findings_count: int = 0
    latest_analysis: AnalysisRunOut | None = None
    branches: list[BranchOut] = Field(default_factory=list)


class SymbolOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    file_revision_id: str
    name: str
    kind: str
    start_line: int
    end_line: int
    start_col: int
    end_col: int
    signature: str | None = None


class FileRevisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    path: str
    change_status: str
    previous_path: str | None = None
    language: str
    content_hash: str
    additions: int = 0
    deletions: int = 0
    patch: str | None = None
    parse_status: str
    parser_engine: str | None = None
    error_message: str | None = None
    symbols: list[SymbolOut] = Field(default_factory=list)


class CommitSummaryOut(BaseModel):
    id: str
    repository_id: str
    branch_name: str | None = None
    sha: str
    short_sha: str
    parent_shas: list[str] = Field(default_factory=list)
    author_name: str
    author_email: str
    message: str
    committed_at: datetime
    changed_files_count: int = 0
    latest_analysis: AnalysisRunOut | None = None


class CommitDetailOut(CommitSummaryOut):
    changed_files: list[dict[str, Any]] = Field(default_factory=list)
    file_revisions: list[FileRevisionOut] = Field(default_factory=list)
    analyses: list[AnalysisRunOut] = Field(default_factory=list)
    test_runs: list[TestRunOut] = Field(default_factory=list)
    findings: list[FindingOut] = Field(default_factory=list)
    explanation: ExplanationOut | None = None


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    analysis_id: str
    commit_id: str = ""
    commit_sha: str | None = None
    repository_id: str = ""
    category: str
    priority: str
    rule_id: str
    title: str
    file_path: str
    start_line: int
    end_line: int
    symbol_name: str | None = None
    description: str
    evidence: str
    evidence_basis: str
    confidence: str
    review_status: str
    suggested_action: str | None = None
    analyzer_name: str
    analyzer_version: str
    created_at: datetime


class FindingReviewRequest(BaseModel):
    disposition: ReviewStatus
    user_ref: str = "developer"
    note: str | None = None


class FeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    finding_id: str
    user_ref: str
    disposition: str
    note: str | None = None
    created_at: datetime


class OriginCandidateOut(BaseModel):
    id: str
    finding_id: str | None = None
    comparison_id: str | None = None
    candidate_commit_id: str
    candidate_sha: str
    candidate_message: str
    file_path: str | None = None
    symbol_name: str | None = None
    rank: int
    confidence: str
    evidence: str
    explanation: str
    validation_status: str
    created_at: datetime


class OriginValidationRequest(BaseModel):
    validation_status: ValidationStatus


class TestResultInput(BaseModel):
    stable_test_id: str = Field(..., min_length=1, max_length=512)
    outcome: TestOutcome
    duration_ms: int | None = Field(default=None, ge=0)
    failure_summary: str | None = None


class TestRunImportRequest(BaseModel):
    provider_run_id: str = Field(..., min_length=1, max_length=255)
    attempt: int = Field(default=1, ge=1)
    environment: dict[str, str] = Field(default_factory=dict)
    results: list[TestResultInput] = Field(default_factory=list)
    recorded_at: datetime | None = None


class TestResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    test_run_id: str
    stable_test_id: str
    outcome: str
    duration_ms: int | None = None
    failure_summary: str | None = None


class TestRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    commit_id: str
    provider_run_id: str
    attempt: int
    outcome: str
    environment: dict[str, str] = Field(default_factory=dict)
    missing_tests: bool
    recorded_at: datetime
    results: list[TestResultOut] = Field(default_factory=list)


class ComparisonOut(BaseModel):
    id: str
    repository_id: str
    baseline_commit_id: str
    baseline_sha: str
    current_commit_id: str
    current_sha: str
    environment_compatible: bool
    compatibility_notes: str | None = None
    result_summary: dict[str, Any] = Field(default_factory=dict)
    file_diffs: list[dict[str, Any]] = Field(default_factory=list)
    origin_candidates: list[OriginCandidateOut] = Field(default_factory=list)
    created_at: datetime


class ExplanationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    analysis_id: str
    finding_id: str | None = None
    model_id: str
    prompt_version: str
    status: str
    evidence_references: list[dict[str, Any]] = Field(default_factory=list)
    content: dict[str, Any] = Field(default_factory=dict)
    token_usage: dict[str, int] = Field(default_factory=dict)
    error_message: str | None = None
    created_at: datetime


class AnalysisTriggerRequest(BaseModel):
    baseline_commit_id: str | None = None
    force: bool = True
    generate_ai_explanation: bool = True


class AnalysisTriggerResponse(BaseModel):
    analysis_id: str
    job_id: str | None = None
    status: str
    status_url: str
    deduplicated: bool = False


class EventDeliveryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    provider: str
    provider_delivery_id: str
    event_type: str
    repository_id: str | None = None
    processing_status: str
    error_message: str | None = None
    received_at: datetime
    processed_at: datetime | None = None


class ReportOut(BaseModel):
    repository_id: str
    repository_name: str
    period_start: datetime | None = None
    period_end: datetime | None = None
    branch: str | None = None
    contributor: str | None = None
    total_commits: int
    total_analyses: int
    completed_analyses: int
    partial_analyses: int
    failed_analyses: int
    findings_by_category: dict[str, int]
    findings_by_status: dict[str, int]
    recurring_findings: list[dict[str, Any]]
    regression_history: list[dict[str, Any]]
    quality_trends: list[dict[str, Any]]
    metric_deltas: dict[str, Any]
    suggestions: list[dict[str, Any]]
    methodology_notes: list[str]


CommitDetailOut.model_rebuild()
