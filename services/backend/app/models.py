from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AccessScope(Base):
    """API token scope authorizing access to specific repositories (or all)."""

    __tablename__ = "access_scopes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    allowed_repository_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    allow_all: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Repository(Base):
    __tablename__ = "repositories"
    __table_args__ = (
        UniqueConstraint("provider", "provider_repo_id", name="uq_repositories_provider_repo_id"),
        Index("ix_repositories_owner_name", "owner", "name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    provider: Mapped[str] = mapped_column(String(32), default="github", nullable=False)
    provider_repo_id: Mapped[str] = mapped_column(String(128), nullable=False)
    installation_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    owner: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    default_branch: Mapped[str] = mapped_column(String(255), default="main", nullable=False)
    monitoring_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    connection_status: Mapped[str] = mapped_column(String(32), default="connected", nullable=False)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    analysis_config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    branches: Mapped[list[Branch]] = relationship(back_populates="repository", cascade="all, delete-orphan")
    commits: Mapped[list[Commit]] = relationship(back_populates="repository", cascade="all, delete-orphan")


class Branch(Base):
    __tablename__ = "branches"
    __table_args__ = (UniqueConstraint("repository_id", "name", name="uq_branches_repo_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    head_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    monitoring_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    repository: Mapped[Repository] = relationship(back_populates="branches")


class Commit(Base):
    __tablename__ = "commits"
    __table_args__ = (
        UniqueConstraint("repository_id", "sha", name="uq_commits_repo_sha"),
        Index("ix_commits_repo_committed_at", "repository_id", "committed_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_name: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    sha: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    parent_shas: Mapped[list[str]] = mapped_column(JSON, default=list)
    author_name: Mapped[str] = mapped_column(String(255), nullable=False)
    author_email: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    changed_files: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    committed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    repository: Mapped[Repository] = relationship(back_populates="commits")
    analyses: Mapped[list[AnalysisRun]] = relationship(
        back_populates="commit",
        foreign_keys="AnalysisRun.commit_id",
        cascade="all, delete-orphan",
    )
    file_revisions: Mapped[list[FileRevision]] = relationship(back_populates="commit", cascade="all, delete-orphan")
    test_runs: Mapped[list[TestRun]] = relationship(back_populates="commit", cascade="all, delete-orphan")


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"
    __table_args__ = (
        Index("ix_analysis_runs_commit_created", "commit_id", "created_at"),
        Index("ix_analysis_runs_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    commit_id: Mapped[str] = mapped_column(ForeignKey("commits.id", ondelete="CASCADE"), nullable=False, index=True)
    baseline_commit_id: Mapped[str | None] = mapped_column(
        ForeignKey("commits.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    analyzer_version: Mapped[str] = mapped_column(String(128), default="pending", nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    celery_task_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    stage: Mapped[str | None] = mapped_column(String(64), nullable=True)
    partial_notes: Mapped[list[str]] = mapped_column(JSON, default=list)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    commit: Mapped[Commit] = relationship(back_populates="analyses", foreign_keys=[commit_id])
    baseline_commit: Mapped[Commit | None] = relationship(foreign_keys=[baseline_commit_id])
    findings: Mapped[list[Finding]] = relationship(back_populates="analysis", cascade="all, delete-orphan")
    explanations: Mapped[list[Explanation]] = relationship(back_populates="analysis", cascade="all, delete-orphan")


class FileRevision(Base):
    __tablename__ = "file_revisions"
    __table_args__ = (
        UniqueConstraint("commit_id", "path", name="uq_file_revisions_commit_path"),
        Index("ix_file_revisions_content_hash", "content_hash"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    commit_id: Mapped[str] = mapped_column(ForeignKey("commits.id", ondelete="CASCADE"), nullable=False, index=True)
    path: Mapped[str] = mapped_column(String(1024), nullable=False)
    change_status: Mapped[str] = mapped_column(String(32), default="modified", nullable=False)
    previous_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    language: Mapped[str] = mapped_column(String(64), default="unknown", nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    patch: Mapped[str | None] = mapped_column(Text, nullable=True)
    additions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    deletions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    parse_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    parser_engine: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    commit: Mapped[Commit] = relationship(back_populates="file_revisions")
    symbols: Mapped[list[Symbol]] = relationship(back_populates="file_revision", cascade="all, delete-orphan")


class Symbol(Base):
    __tablename__ = "symbols"
    __table_args__ = (Index("ix_symbols_file_name", "file_revision_id", "name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    file_revision_id: Mapped[str] = mapped_column(
        ForeignKey("file_revisions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)  # function, class, method, import
    start_line: Mapped[int] = mapped_column(Integer, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False)
    start_col: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    end_col: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    signature: Mapped[str | None] = mapped_column(Text, nullable=True)

    file_revision: Mapped[FileRevision] = relationship(back_populates="symbols")


class Relationship(Base):
    __tablename__ = "symbol_relationships"
    __table_args__ = (Index("ix_symbol_relationships_source", "source_symbol_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    source_symbol_id: Mapped[str] = mapped_column(
        ForeignKey("symbols.id", ondelete="CASCADE"), nullable=False
    )
    target_symbol_id: Mapped[str | None] = mapped_column(
        ForeignKey("symbols.id", ondelete="SET NULL"), nullable=True
    )
    target_name: Mapped[str] = mapped_column(String(512), nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(64), nullable=False)  # calls, imports, inherits, references
    resolution_status: Mapped[str] = mapped_column(String(32), default="unresolved", nullable=False)  # resolved, unresolved


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = (
        Index("ix_findings_analysis_category", "analysis_id", "category"),
        Index("ix_findings_review_status", "review_status"),
        Index("ix_findings_rule_file", "rule_id", "file_path"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    analysis_id: Mapped[str] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    priority: Mapped[str] = mapped_column(String(32), default="medium", nullable=False)
    rule_id: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    symbol_name: Mapped[str | None] = mapped_column(String(512), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_basis: Mapped[str] = mapped_column(String(32), default="observed", nullable=False)  # observed | inferred
    confidence: Mapped[str] = mapped_column(String(32), default="medium", nullable=False)  # high | medium | low | uncertain
    review_status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)  # open | confirmed | dismissed | wont_fix
    suggested_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    analyzer_name: Mapped[str] = mapped_column(String(64), default="builtin", nullable=False)
    analyzer_version: Mapped[str] = mapped_column(String(64), default="1.0.0", nullable=False)
    fingerprint: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    analysis: Mapped[AnalysisRun] = relationship(back_populates="findings")
    feedback_entries: Mapped[list[Feedback]] = relationship(back_populates="finding", cascade="all, delete-orphan")
    origin_candidates: Mapped[list[OriginCandidate]] = relationship(
        back_populates="finding", cascade="all, delete-orphan"
    )


class TestRun(Base):
    __tablename__ = "test_runs"
    __table_args__ = (
        UniqueConstraint("commit_id", "provider_run_id", "attempt", name="uq_test_runs_commit_provider_attempt"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    commit_id: Mapped[str] = mapped_column(ForeignKey("commits.id", ondelete="CASCADE"), nullable=False, index=True)
    provider_run_id: Mapped[str] = mapped_column(String(255), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), default="unknown", nullable=False)
    environment: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    missing_tests: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    commit: Mapped[Commit] = relationship(back_populates="test_runs")
    results: Mapped[list[TestResult]] = relationship(back_populates="test_run", cascade="all, delete-orphan")


class TestResult(Base):
    __tablename__ = "test_results"
    __table_args__ = (
        UniqueConstraint("test_run_id", "stable_test_id", name="uq_test_results_run_stable_id"),
        Index("ix_test_results_stable_id", "stable_test_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    test_run_id: Mapped[str] = mapped_column(ForeignKey("test_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    stable_test_id: Mapped[str] = mapped_column(String(512), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)  # passed | failed | skipped | flaky
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    failure_summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    test_run: Mapped[TestRun] = relationship(back_populates="results")


class Comparison(Base):
    __tablename__ = "comparisons"
    __table_args__ = (
        UniqueConstraint("baseline_commit_id", "current_commit_id", name="uq_comparisons_baseline_current"),
        Index("ix_comparisons_repo_created", "repository_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False, index=True)
    baseline_commit_id: Mapped[str] = mapped_column(ForeignKey("commits.id", ondelete="CASCADE"), nullable=False)
    current_commit_id: Mapped[str] = mapped_column(ForeignKey("commits.id", ondelete="CASCADE"), nullable=False)
    environment_compatible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    compatibility_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    result_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    origin_candidates: Mapped[list[OriginCandidate]] = relationship(back_populates="comparison")


class OriginCandidate(Base):
    __tablename__ = "origin_candidates"
    __table_args__ = (Index("ix_origin_candidates_finding_rank", "finding_id", "rank"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    finding_id: Mapped[str | None] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), nullable=True, index=True)
    comparison_id: Mapped[str | None] = mapped_column(
        ForeignKey("comparisons.id", ondelete="CASCADE"), nullable=True, index=True
    )
    candidate_commit_id: Mapped[str] = mapped_column(ForeignKey("commits.id", ondelete="CASCADE"), nullable=False)
    file_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    symbol_name: Mapped[str | None] = mapped_column(String(512), nullable=True)
    rank: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    confidence: Mapped[str] = mapped_column(String(32), default="uncertain", nullable=False)
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    validation_status: Mapped[str] = mapped_column(String(32), default="unvalidated", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    finding: Mapped[Finding | None] = relationship(back_populates="origin_candidates")
    comparison: Mapped[Comparison | None] = relationship(back_populates="origin_candidates")
    candidate_commit: Mapped[Commit] = relationship()


class Explanation(Base):
    __tablename__ = "explanations"
    __table_args__ = (Index("ix_explanations_analysis_finding", "analysis_id", "finding_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    analysis_id: Mapped[str] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    finding_id: Mapped[str | None] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), nullable=True, index=True)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(64), default="v1", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="completed", nullable=False)  # completed | fallback | unavailable | failed
    evidence_references: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    content: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    token_usage: Mapped[dict[str, int]] = mapped_column(JSON, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    analysis: Mapped[AnalysisRun] = relationship(back_populates="explanations")


class Feedback(Base):
    __tablename__ = "feedback"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    finding_id: Mapped[str] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), nullable=False, index=True)
    user_ref: Mapped[str] = mapped_column(String(255), default="developer", nullable=False)
    disposition: Mapped[str] = mapped_column(String(32), nullable=False)  # confirmed | dismissed | wont_fix | open
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    finding: Mapped[Finding] = relationship(back_populates="feedback_entries")


class EventDelivery(Base):
    __tablename__ = "event_deliveries"
    __table_args__ = (
        UniqueConstraint("provider", "provider_delivery_id", name="uq_event_deliveries_provider_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    provider: Mapped[str] = mapped_column(String(32), default="github", nullable=False)
    provider_delivery_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(64), default="push", nullable=False)
    repository_id: Mapped[str | None] = mapped_column(
        ForeignKey("repositories.id", ondelete="SET NULL"), nullable=True
    )
    processing_status: Mapped[str] = mapped_column(String(32), default="received", nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
