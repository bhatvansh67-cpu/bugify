from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

# Ensure backend services are importable
_BACKEND_DIR = str(Path(__file__).resolve().parents[2] / "backend")
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.auth import AuthContext
from app.errors import AppError, NotFoundError
from app.models import (
    AnalysisRun,
    Commit,
    Comparison,
    Explanation,
    Finding,
    OriginCandidate,
    Repository,
)
from app.ai import generate_explanation
from app.services.regression import compare_commits
from app.services.reports import generate_repository_report, latest_analysis_ids_for_repo


def list_repositories_tool(db: Session, auth: AuthContext) -> dict[str, Any]:
    stmt = select(Repository).order_by(Repository.owner, Repository.name)
    if not auth.allow_all:
        stmt = stmt.where(Repository.id.in_(auth.allowed_repository_ids or {"__none__"}))
    repos = list(db.scalars(stmt))
    return {
        "status": "ok",
        "repositories": [
            {
                "id": r.id,
                "full_name": f"{r.owner}/{r.name}",
                "default_branch": r.default_branch,
                "monitoring_enabled": r.monitoring_enabled,
                "connection_status": r.connection_status,
                "last_synced_at": r.last_synced_at.isoformat() if r.last_synced_at else None,
            }
            for r in repos
        ],
        "limitations": [],
    }


def get_commit_summary_tool(db: Session, auth: AuthContext, commit_id: str) -> dict[str, Any]:
    commit = db.get(Commit, commit_id)
    if commit is None:
        raise NotFoundError("Commit", commit_id)
    auth.require_repo(commit.repository_id)
    latest = db.scalar(
        select(AnalysisRun).where(AnalysisRun.commit_id == commit.id).order_by(desc(AnalysisRun.created_at)).limit(1)
    )
    findings_count = len(latest.findings) if latest else 0
    return {
        "status": latest.status if latest else "not_analyzed",
        "commit": {
            "id": commit.id,
            "repository_id": commit.repository_id,
            "sha": commit.sha,
            "branch": commit.branch_name,
            "author": commit.author_name,
            "message": commit.message,
            "committed_at": commit.committed_at.isoformat(),
            "changed_files": [f.get("path") for f in (commit.changed_files or [])],
        },
        "analysis": {
            "id": latest.id,
            "status": latest.status,
            "analyzer_version": latest.analyzer_version,
            "findings_count": findings_count,
            "partial_notes": latest.partial_notes or [],
        }
        if latest
        else None,
        "evidence_references": [{"type": "commit", "id": commit.id, "label": commit.sha[:7]}],
        "limitations": latest.partial_notes if latest else ["No analysis run has completed for this commit."],
    }


def list_findings_tool(
    db: Session,
    auth: AuthContext,
    repository_id: str,
    category: str | None = None,
    review_status: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    auth.require_repo(repository_id)
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise NotFoundError("Repository", repository_id)
    latest_ids = latest_analysis_ids_for_repo(db, repository_id)
    if not latest_ids:
        return {"status": "ok", "repository_id": repository_id, "count": 0, "findings": [], "limitations": []}
    stmt = select(Finding).where(Finding.analysis_id.in_(latest_ids))
    if category:
        stmt = stmt.where(Finding.category == category)
    if review_status:
        stmt = stmt.where(Finding.review_status == review_status)
    findings = list(db.scalars(stmt.order_by(desc(Finding.created_at)).limit(min(max(limit, 1), 200))))
    return {
        "status": "ok",
        "repository_id": repository_id,
        "count": len(findings),
        "findings": [
            {
                "id": f.id,
                "commit_id": f.analysis.commit_id,
                "commit_sha": f.analysis.commit.sha[:7],
                "category": f.category,
                "priority": f.priority,
                "rule_id": f.rule_id,
                "title": f.title,
                "file_path": f.file_path,
                "start_line": f.start_line,
                "end_line": f.end_line,
                "evidence_basis": f.evidence_basis,
                "confidence": f.confidence,
                "review_status": f.review_status,
                "evidence": f.evidence,
            }
            for f in findings
        ],
        "limitations": [],
    }


def compare_commits_tool(
    db: Session,
    auth: AuthContext,
    baseline_commit_id: str,
    current_commit_id: str,
) -> dict[str, Any]:
    base = db.get(Commit, baseline_commit_id)
    if base is None:
        raise NotFoundError("Commit", baseline_commit_id)
    curr = db.get(Commit, current_commit_id)
    if curr is None:
        raise NotFoundError("Commit", current_commit_id)
    auth.require_repo(base.repository_id)
    if base.repository_id != curr.repository_id:
        raise AppError("cross_repo", "Commits must belong to the same repository.", status_code=400)
    comp = compare_commits(db, baseline_commit=base, current_commit=curr, persist=True)
    return {
        "status": "ok",
        "comparison_id": comp.id,
        "baseline_sha": base.sha,
        "current_sha": curr.sha,
        "environment_compatible": comp.environment_compatible,
        "compatibility_notes": comp.compatibility_notes,
        "summary": comp.result_summary,
        "evidence_references": [
            {"type": "commit", "id": base.id, "label": base.sha[:7]},
            {"type": "commit", "id": curr.id, "label": curr.sha[:7]},
        ],
        "limitations": [comp.compatibility_notes] if comp.compatibility_notes else [],
    }


def get_regressions_tool(db: Session, auth: AuthContext, repository_id: str) -> dict[str, Any]:
    auth.require_repo(repository_id)
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise NotFoundError("Repository", repository_id)
    comps = list(
        db.scalars(select(Comparison).where(Comparison.repository_id == repository_id).order_by(desc(Comparison.created_at)))
    )
    items = []
    for c in comps:
        s = c.result_summary or {}
        if s.get("regressions", 0) > 0 or s.get("uncertain"):
            base = db.get(Commit, c.baseline_commit_id)
            curr = db.get(Commit, c.current_commit_id)
            items.append(
                {
                    "comparison_id": c.id,
                    "baseline_sha": base.sha[:7] if base else "",
                    "current_sha": curr.sha[:7] if curr else "",
                    "regressions": s.get("regressions", 0),
                    "missing_tests": s.get("missing_tests", 0),
                    "uncertain": s.get("uncertain", False),
                    "compatibility_notes": c.compatibility_notes,
                    "regressed_tests": [
                        t for t in (s.get("test_transitions") or []) if t.get("classification") in {"regression", "uncertain"}
                    ],
                }
            )
    return {"status": "ok", "repository_id": repository_id, "regressions": items, "limitations": []}


def get_origin_candidates_tool(
    db: Session,
    auth: AuthContext,
    finding_id: str | None = None,
    comparison_id: str | None = None,
) -> dict[str, Any]:
    if not finding_id and not comparison_id:
        raise AppError("missing_target", "Provide finding_id or comparison_id.", status_code=400)
    if finding_id:
        finding = db.get(Finding, finding_id)
        if finding is None:
            raise NotFoundError("Finding", finding_id)
        auth.require_repo(finding.analysis.commit.repository_id)
        rows = list(
            db.scalars(
                select(OriginCandidate).where(OriginCandidate.finding_id == finding_id).order_by(OriginCandidate.rank.asc())
            )
        )
    else:
        comp = db.get(Comparison, comparison_id)
        if comp is None:
            raise NotFoundError("Comparison", comparison_id or "")
        auth.require_repo(comp.repository_id)
        rows = list(
            db.scalars(
                select(OriginCandidate)
                .where(OriginCandidate.comparison_id == comparison_id)
                .order_by(OriginCandidate.rank.asc())
            )
        )
    return {
        "status": "ok",
        "candidates": [
            {
                "id": oc.id,
                "rank": oc.rank,
                "candidate_commit_id": oc.candidate_commit_id,
                "candidate_sha": oc.candidate_commit.sha[:7],
                "file_path": oc.file_path,
                "symbol_name": oc.symbol_name,
                "confidence": oc.confidence,
                "validation_status": oc.validation_status,
                "evidence": oc.evidence,
                "explanation": oc.explanation,
            }
            for oc in rows
        ],
        "limitations": ["Candidates remain unvalidated hypotheses until confirmed by a developer."],
    }


def get_finding_explanation_tool(db: Session, auth: AuthContext, finding_id: str) -> dict[str, Any]:
    finding = db.get(Finding, finding_id)
    if finding is None:
        raise NotFoundError("Finding", finding_id)
    auth.require_repo(finding.analysis.commit.repository_id)
    exp = db.scalar(
        select(Explanation).where(Explanation.finding_id == finding.id).order_by(desc(Explanation.created_at)).limit(1)
    )
    if exp is None:
        exp = generate_explanation(
            db, analysis=finding.analysis, findings=list(finding.analysis.findings), target_finding=finding
        )
    return {
        "status": exp.status,
        "model_id": exp.model_id,
        "prompt_version": exp.prompt_version,
        "content": exp.content,
        "evidence_references": exp.evidence_references,
        "limitations": (exp.content or {}).get("limitations", []),
    }


def get_repository_report_tool(
    db: Session,
    auth: AuthContext,
    repository_id: str,
    branch: str | None = None,
    contributor: str | None = None,
) -> dict[str, Any]:
    auth.require_repo(repository_id)
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise NotFoundError("Repository", repository_id)
    report = generate_repository_report(db, repo=repo, branch=branch, contributor=contributor)
    return {"status": "ok", "report": report, "limitations": report["methodology_notes"]}
