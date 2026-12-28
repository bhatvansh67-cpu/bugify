from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AnalysisRun, Commit, Comparison, Finding, Repository


def latest_analysis_ids_for_repo(db: Session, repository_id: str, branch: str | None = None) -> list[str]:
    """Return the newest AnalysisRun id for each commit in a repository."""
    stmt = (
        select(AnalysisRun.commit_id, AnalysisRun.id)
        .join(Commit, AnalysisRun.commit_id == Commit.id)
        .where(Commit.repository_id == repository_id)
        .order_by(AnalysisRun.created_at.asc(), AnalysisRun.attempt.asc())
    )
    if branch:
        stmt = stmt.where(Commit.branch_name == branch)
    latest: dict[str, str] = {}
    for commit_id, analysis_id in db.execute(stmt):
        latest[commit_id] = analysis_id
    return list(latest.values())


def generate_repository_report(
    db: Session,
    *,
    repo: Repository,
    period_start: datetime | None = None,
    period_end: datetime | None = None,
    branch: str | None = None,
    contributor: str | None = None,
) -> dict[str, Any]:
    """Build an evidence-linked repository report without simplistic developer rankings."""
    stmt = select(Commit).where(Commit.repository_id == repo.id)
    if period_start is not None:
        stmt = stmt.where(Commit.committed_at >= period_start)
    if period_end is not None:
        stmt = stmt.where(Commit.committed_at <= period_end)
    if branch:
        stmt = stmt.where(Commit.branch_name == branch)
    if contributor:
        stmt = stmt.where(Commit.author_name.ilike(f"%{contributor}%"))
    stmt = stmt.order_by(Commit.committed_at.asc())

    commits = list(db.scalars(stmt))
    commit_ids = {c.id for c in commits}
    commit_by_id = {c.id: c for c in commits}

    analyses: list[AnalysisRun] = []
    if commit_ids:
        analyses = list(
            db.scalars(
                select(AnalysisRun)
                .where(AnalysisRun.commit_id.in_(commit_ids))
                .order_by(AnalysisRun.created_at.asc())
            )
        )

    # Latest analysis per commit for trend clarity
    latest_by_commit: dict[str, AnalysisRun] = {}
    for a in analyses:
        latest_by_commit[a.commit_id] = a

    findings: list[Finding] = []
    if latest_by_commit:
        findings = list(
            db.scalars(select(Finding).where(Finding.analysis_id.in_([a.id for a in latest_by_commit.values()])))
        )

    by_category: Counter[str] = Counter(f.category for f in findings)
    by_status: Counter[str] = Counter(f.review_status for f in findings)

    # Recurring rules across multiple commits/files
    rule_occurrences: dict[str, dict[str, Any]] = {}
    for f in findings:
        entry = rule_occurrences.setdefault(
            f.rule_id,
            {
                "rule_id": f.rule_id,
                "category": f.category,
                "title": f.title,
                "count": 0,
                "files": set(),
                "sample_finding_id": f.id,
                "sample_commit_id": f.analysis.commit_id,
            },
        )
        entry["count"] += 1
        entry["files"].add(f.file_path)

    recurring = sorted(
        [
            {
                "rule_id": v["rule_id"],
                "category": v["category"],
                "title": v["title"],
                "occurrences": v["count"],
                "affected_files": sorted(v["files"])[:5],
                "sample_finding_id": v["sample_finding_id"],
                "sample_commit_id": v["sample_commit_id"],
            }
            for v in rule_occurrences.values()
        ],
        key=lambda x: x["occurrences"],
        reverse=True,
    )[:10]

    # Regression history
    comparisons = list(
        db.scalars(
            select(Comparison)
            .where(Comparison.repository_id == repo.id)
            .order_by(Comparison.created_at.desc())
        )
    )
    regression_history: list[dict[str, Any]] = []
    for comp in comparisons:
        if comp.current_commit_id not in commit_ids:
            continue
        summary = comp.result_summary or {}
        if summary.get("regressions", 0) > 0 or summary.get("uncertain"):
            base_c = commit_by_id.get(comp.baseline_commit_id) or db.get(Commit, comp.baseline_commit_id)
            curr_c = commit_by_id.get(comp.current_commit_id) or db.get(Commit, comp.current_commit_id)
            regression_history.append(
                {
                    "comparison_id": comp.id,
                    "baseline_commit_id": comp.baseline_commit_id,
                    "baseline_sha": base_c.sha[:7] if base_c else "unknown",
                    "current_commit_id": comp.current_commit_id,
                    "current_sha": curr_c.sha[:7] if curr_c else "unknown",
                    "regressions": summary.get("regressions", 0),
                    "fixed_tests": summary.get("fixed_tests", 0),
                    "missing_tests": summary.get("missing_tests", 0),
                    "uncertain": summary.get("uncertain", False),
                    "created_at": comp.created_at.isoformat(),
                }
            )

    # Quality trend points keyed by date
    findings_per_analysis: dict[str, int] = Counter(f.analysis_id for f in findings)
    trend_buckets: dict[str, dict[str, int]] = defaultdict(lambda: {"commits": 0, "findings": 0})
    for c in commits:
        day = c.committed_at.strftime("%Y-%m-%d")
        trend_buckets[day]["commits"] += 1
        latest = latest_by_commit.get(c.id)
        if latest:
            trend_buckets[day]["findings"] += findings_per_analysis.get(latest.id, 0)

    quality_trends = [
        {"date": day, "commits": vals["commits"], "findings": vals["findings"]}
        for day, vals in sorted(trend_buckets.items())
    ]

    # Deltas (measured first vs last trend point when >= 2 exist)
    if len(quality_trends) >= 2:
        delta_findings = quality_trends[-1]["findings"] - quality_trends[0]["findings"]
        metric_deltas = {
            "findings_delta_measured": delta_findings,
            "start_date": quality_trends[0]["date"],
            "end_date": quality_trends[-1]["date"],
            "basis": "measured",
        }
    else:
        metric_deltas = {
            "findings_delta_measured": None,
            "basis": "insufficient_history",
        }

    # Evidence-linked maintainability suggestions
    suggestions: list[dict[str, Any]] = []
    for item in recurring[:5]:
        suggestions.append(
            {
                "title": f"Address recurring rule {item['rule_id']} ({item['occurrences']} occurrences)",
                "rationale": f"Rule '{item['title']}' appeared across {len(item['affected_files'])} file(s): {', '.join(item['affected_files'])}.",
                "expected_benefit": "Reduces repeated defect patterns and review friction.",
                "impact_basis": "estimated",
                "evidence_ref": {
                    "rule_id": item["rule_id"],
                    "finding_id": item["sample_finding_id"],
                    "commit_id": item["sample_commit_id"],
                },
            }
        )

    return {
        "repository_id": repo.id,
        "repository_name": f"{repo.owner}/{repo.name}",
        "period_start": period_start,
        "period_end": period_end,
        "branch": branch,
        "contributor": contributor,
        "total_commits": len(commits),
        "total_analyses": len(analyses),
        "completed_analyses": sum(1 for a in analyses if a.status == "completed"),
        "partial_analyses": sum(1 for a in analyses if a.status == "partial"),
        "failed_analyses": sum(1 for a in analyses if a.status == "failed"),
        "findings_by_category": dict(by_category),
        "findings_by_status": dict(by_status),
        "recurring_findings": recurring,
        "regression_history": regression_history,
        "quality_trends": quality_trends,
        "metric_deltas": metric_deltas,
        "suggestions": suggestions,
        "methodology_notes": [
            "Counts aggregate only the latest analysis run per commit within the selected filters.",
            "Missing CI test results are reported separately and never counted as failures.",
            "Suggestions label expected impact as 'estimated'; no individual developer rankings are computed.",
        ],
    }
