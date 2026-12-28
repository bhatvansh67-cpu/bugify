"""Initial database schema for Bugify repository intelligence platform.

Revision ID: 0001_initial_schema
Revises: None
Create Date: 2026-12-28
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "access_scopes",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("token_hash", sa.String(length=128), nullable=False),
        sa.Column("allowed_repository_ids", sa.JSON(), nullable=False),
        sa.Column("allow_all", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("token_hash", name="uq_access_scopes_token_hash"),
    )
    op.create_index("ix_access_scopes_token_hash", "access_scopes", ["token_hash"])

    op.create_table(
        "repositories",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("provider", sa.String(length=32), nullable=False, server_default="github"),
        sa.Column("provider_repo_id", sa.String(length=128), nullable=False),
        sa.Column("installation_id", sa.String(length=128), nullable=True),
        sa.Column("owner", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("default_branch", sa.String(length=255), nullable=False, server_default="main"),
        sa.Column("monitoring_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("connection_status", sa.String(length=32), nullable=False, server_default="connected"),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("analysis_config", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("provider", "provider_repo_id", name="uq_repositories_provider_repo_id"),
    )
    op.create_index("ix_repositories_owner_name", "repositories", ["owner", "name"])

    op.create_table(
        "branches",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("repository_id", sa.String(length=36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("head_sha", sa.String(length=64), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("monitoring_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("repository_id", "name", name="uq_branches_repo_name"),
    )
    op.create_index("ix_branches_repository_id", "branches", ["repository_id"])

    op.create_table(
        "commits",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("repository_id", sa.String(length=36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_name", sa.String(length=255), nullable=True),
        sa.Column("sha", sa.String(length=64), nullable=False),
        sa.Column("parent_shas", sa.JSON(), nullable=False),
        sa.Column("author_name", sa.String(length=255), nullable=False),
        sa.Column("author_email", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("changed_files", sa.JSON(), nullable=False),
        sa.Column("committed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("repository_id", "sha", name="uq_commits_repo_sha"),
    )
    op.create_index("ix_commits_repository_id", "commits", ["repository_id"])
    op.create_index("ix_commits_branch_name", "commits", ["branch_name"])
    op.create_index("ix_commits_sha", "commits", ["sha"])
    op.create_index("ix_commits_repo_committed_at", "commits", ["repository_id", "committed_at"])

    op.create_table(
        "analysis_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("commit_id", sa.String(length=36), sa.ForeignKey("commits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("baseline_commit_id", sa.String(length=36), sa.ForeignKey("commits.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("analyzer_version", sa.String(length=128), nullable=False, server_default="pending"),
        sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("celery_task_id", sa.String(length=128), nullable=True),
        sa.Column("idempotency_key", sa.String(length=255), nullable=True),
        sa.Column("stage", sa.String(length=64), nullable=True),
        sa.Column("partial_notes", sa.JSON(), nullable=False),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_analysis_runs_commit_id", "analysis_runs", ["commit_id"])
    op.create_index("ix_analysis_runs_idempotency_key", "analysis_runs", ["idempotency_key"])
    op.create_index("ix_analysis_runs_commit_created", "analysis_runs", ["commit_id", "created_at"])
    op.create_index("ix_analysis_runs_status", "analysis_runs", ["status"])

    op.create_table(
        "file_revisions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("commit_id", sa.String(length=36), sa.ForeignKey("commits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path", sa.String(length=1024), nullable=False),
        sa.Column("change_status", sa.String(length=32), nullable=False, server_default="modified"),
        sa.Column("previous_path", sa.String(length=1024), nullable=True),
        sa.Column("language", sa.String(length=64), nullable=False, server_default="unknown"),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("patch", sa.Text(), nullable=True),
        sa.Column("additions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("deletions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("parse_status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("parser_engine", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("commit_id", "path", name="uq_file_revisions_commit_path"),
    )
    op.create_index("ix_file_revisions_commit_id", "file_revisions", ["commit_id"])
    op.create_index("ix_file_revisions_content_hash", "file_revisions", ["content_hash"])

    op.create_table(
        "symbols",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("file_revision_id", sa.String(length=36), sa.ForeignKey("file_revisions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=512), nullable=False),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("start_col", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("end_col", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("signature", sa.Text(), nullable=True),
    )
    op.create_index("ix_symbols_file_revision_id", "symbols", ["file_revision_id"])
    op.create_index("ix_symbols_file_name", "symbols", ["file_revision_id", "name"])

    op.create_table(
        "symbol_relationships",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("source_symbol_id", sa.String(length=36), sa.ForeignKey("symbols.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_symbol_id", sa.String(length=36), sa.ForeignKey("symbols.id", ondelete="SET NULL"), nullable=True),
        sa.Column("target_name", sa.String(length=512), nullable=False),
        sa.Column("relationship_type", sa.String(length=64), nullable=False),
        sa.Column("resolution_status", sa.String(length=32), nullable=False, server_default="unresolved"),
    )
    op.create_index("ix_symbol_relationships_source", "symbol_relationships", ["source_symbol_id"])

    op.create_table(
        "findings",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("analysis_id", sa.String(length=36), sa.ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("priority", sa.String(length=32), nullable=False, server_default="medium"),
        sa.Column("rule_id", sa.String(length=255), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("file_path", sa.String(length=1024), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("end_line", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("symbol_name", sa.String(length=512), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column("evidence_basis", sa.String(length=32), nullable=False, server_default="observed"),
        sa.Column("confidence", sa.String(length=32), nullable=False, server_default="medium"),
        sa.Column("review_status", sa.String(length=32), nullable=False, server_default="open"),
        sa.Column("suggested_action", sa.Text(), nullable=True),
        sa.Column("analyzer_name", sa.String(length=64), nullable=False, server_default="builtin"),
        sa.Column("analyzer_version", sa.String(length=64), nullable=False, server_default="1.0.0"),
        sa.Column("fingerprint", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_findings_analysis_id", "findings", ["analysis_id"])
    op.create_index("ix_findings_analysis_category", "findings", ["analysis_id", "category"])
    op.create_index("ix_findings_review_status", "findings", ["review_status"])
    op.create_index("ix_findings_rule_file", "findings", ["rule_id", "file_path"])
    op.create_index("ix_findings_fingerprint", "findings", ["fingerprint"])

    op.create_table(
        "test_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("commit_id", sa.String(length=36), sa.ForeignKey("commits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider_run_id", sa.String(length=255), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("outcome", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("environment", sa.JSON(), nullable=False),
        sa.Column("missing_tests", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("commit_id", "provider_run_id", "attempt", name="uq_test_runs_commit_provider_attempt"),
    )
    op.create_index("ix_test_runs_commit_id", "test_runs", ["commit_id"])

    op.create_table(
        "test_results",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("test_run_id", sa.String(length=36), sa.ForeignKey("test_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stable_test_id", sa.String(length=512), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("failure_summary", sa.Text(), nullable=True),
        sa.UniqueConstraint("test_run_id", "stable_test_id", name="uq_test_results_run_stable_id"),
    )
    op.create_index("ix_test_results_test_run_id", "test_results", ["test_run_id"])
    op.create_index("ix_test_results_stable_id", "test_results", ["stable_test_id"])

    op.create_table(
        "comparisons",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("repository_id", sa.String(length=36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("baseline_commit_id", sa.String(length=36), sa.ForeignKey("commits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("current_commit_id", sa.String(length=36), sa.ForeignKey("commits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("environment_compatible", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("compatibility_notes", sa.Text(), nullable=True),
        sa.Column("result_summary", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("baseline_commit_id", "current_commit_id", name="uq_comparisons_baseline_current"),
    )
    op.create_index("ix_comparisons_repository_id", "comparisons", ["repository_id"])
    op.create_index("ix_comparisons_repo_created", "comparisons", ["repository_id", "created_at"])

    op.create_table(
        "origin_candidates",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("finding_id", sa.String(length=36), sa.ForeignKey("findings.id", ondelete="CASCADE"), nullable=True),
        sa.Column("comparison_id", sa.String(length=36), sa.ForeignKey("comparisons.id", ondelete="CASCADE"), nullable=True),
        sa.Column("candidate_commit_id", sa.String(length=36), sa.ForeignKey("commits.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_path", sa.String(length=1024), nullable=True),
        sa.Column("symbol_name", sa.String(length=512), nullable=True),
        sa.Column("rank", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("confidence", sa.String(length=32), nullable=False, server_default="uncertain"),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("validation_status", sa.String(length=32), nullable=False, server_default="unvalidated"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_origin_candidates_finding_id", "origin_candidates", ["finding_id"])
    op.create_index("ix_origin_candidates_comparison_id", "origin_candidates", ["comparison_id"])
    op.create_index("ix_origin_candidates_finding_rank", "origin_candidates", ["finding_id", "rank"])

    op.create_table(
        "explanations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("analysis_id", sa.String(length=36), sa.ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_id", sa.String(length=36), sa.ForeignKey("findings.id", ondelete="CASCADE"), nullable=True),
        sa.Column("model_id", sa.String(length=128), nullable=False),
        sa.Column("prompt_version", sa.String(length=64), nullable=False, server_default="v1"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="completed"),
        sa.Column("evidence_references", sa.JSON(), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("token_usage", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_explanations_analysis_id", "explanations", ["analysis_id"])
    op.create_index("ix_explanations_finding_id", "explanations", ["finding_id"])
    op.create_index("ix_explanations_analysis_finding", "explanations", ["analysis_id", "finding_id"])

    op.create_table(
        "feedback",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("finding_id", sa.String(length=36), sa.ForeignKey("findings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_ref", sa.String(length=255), nullable=False, server_default="developer"),
        sa.Column("disposition", sa.String(length=32), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_feedback_finding_id", "feedback", ["finding_id"])

    op.create_table(
        "event_deliveries",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("provider", sa.String(length=32), nullable=False, server_default="github"),
        sa.Column("provider_delivery_id", sa.String(length=255), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False, server_default="push"),
        sa.Column("repository_id", sa.String(length=36), sa.ForeignKey("repositories.id", ondelete="SET NULL"), nullable=True),
        sa.Column("processing_status", sa.String(length=32), nullable=False, server_default="received"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("provider", "provider_delivery_id", name="uq_event_deliveries_provider_id"),
    )
    op.create_index("ix_event_deliveries_provider_delivery_id", "event_deliveries", ["provider_delivery_id"])


def downgrade() -> None:
    for table in [
        "event_deliveries",
        "feedback",
        "explanations",
        "origin_candidates",
        "comparisons",
        "test_results",
        "test_runs",
        "findings",
        "symbol_relationships",
        "symbols",
        "file_revisions",
        "analysis_runs",
        "commits",
        "branches",
        "repositories",
        "access_scopes",
    ]:
        op.drop_table(table)
