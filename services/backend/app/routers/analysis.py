from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.auth import AuthContext, get_auth_context
from app.config import get_settings
from app.database import get_db
from app.errors import AppError, NotFoundError, UnauthorizedError
from app.models import (
    AnalysisRun,
    Commit,
    Comparison,
    EventDelivery,
    Explanation,
    Feedback,
    FileRevision,
    Finding,
    OriginCandidate,
    Repository,
    Symbol,
    TestResult,
    TestRun,
)
from app.routers.repositories import serialize_analysis
from app.schemas import (
    AnalysisRunOut,
    AnalysisTriggerRequest,
    AnalysisTriggerResponse,
    CommitDetailOut,
    CommitSummaryOut,
    ComparisonOut,
    EventDeliveryOut,
    ExplanationOut,
    FeedbackOut,
    FileRevisionOut,
    FindingOut,
    FindingReviewRequest,
    OriginCandidateOut,
    OriginValidationRequest,
    PaginatedResponse,
    ReportOut,
    SymbolOut,
    TestResultOut,
    TestRunImportRequest,
    TestRunOut,
)
from app.ai import generate_explanation, get_ai_status
from app.services.github import ingest_push_event, sync_github_actions_test_runs, verify_webhook_signature
from app.services.origin_tracker import (
    compute_origin_candidates_for_comparison,
    compute_origin_candidates_for_finding,
)
from app.services.regression import (
    compare_commits,
    compute_file_diffs,
    import_test_run,
    parse_junit_xml,
    select_baseline_commit,
)
from app.services.reports import generate_repository_report, latest_analysis_ids_for_repo

router = APIRouter(prefix="/v1", tags=["intelligence"])


def _get_dispatch_fn():
    """Lazily resolve Celery enqueue helper so backend works even when worker package lives beside it."""
    services_dir = str(Path(__file__).resolve().parents[3])
    if services_dir not in sys.path:
        sys.path.insert(0, services_dir)
    try:
        from worker.tasks import enqueue_analysis  # type: ignore

        return enqueue_analysis
    except Exception:
        return None


def _serialize_finding(finding: Finding) -> FindingOut:
    commit = finding.analysis.commit if finding.analysis else None
    return FindingOut(
        id=finding.id,
        analysis_id=finding.analysis_id,
        commit_id=commit.id if commit else "",
        commit_sha=commit.sha if commit else None,
        repository_id=commit.repository_id if commit else "",
        category=finding.category,
        priority=finding.priority,
        rule_id=finding.rule_id,
        title=finding.title,
        file_path=finding.file_path,
        start_line=finding.start_line,
        end_line=finding.end_line,
        symbol_name=finding.symbol_name,
        description=finding.description,
        evidence=finding.evidence,
        evidence_basis=finding.evidence_basis,
        confidence=finding.confidence,
        review_status=finding.review_status,
        suggested_action=finding.suggested_action,
        analyzer_name=finding.analyzer_name,
        analyzer_version=finding.analyzer_version,
        created_at=finding.created_at,
    )


def _serialize_origin(oc: OriginCandidate) -> OriginCandidateOut:
    c = oc.candidate_commit
    return OriginCandidateOut(
        id=oc.id,
        finding_id=oc.finding_id,
        comparison_id=oc.comparison_id,
        candidate_commit_id=oc.candidate_commit_id,
        candidate_sha=c.sha if c else "",
        candidate_message=(c.message.splitlines()[0] if c and c.message else ""),
        file_path=oc.file_path,
        symbol_name=oc.symbol_name,
        rank=oc.rank,
        confidence=oc.confidence,
        evidence=oc.evidence,
        explanation=oc.explanation,
        validation_status=oc.validation_status,
        created_at=oc.created_at,
    )


def _serialize_test_run(run: TestRun) -> TestRunOut:
    return TestRunOut(
        id=run.id,
        commit_id=run.commit_id,
        provider_run_id=run.provider_run_id,
        attempt=run.attempt,
        outcome=run.outcome,
        environment=run.environment or {},
        missing_tests=run.missing_tests,
        recorded_at=run.recorded_at,
        results=[TestResultOut.model_validate(r) for r in run.results],
    )


def _serialize_comparison(db: Session, comp: Comparison, include_diffs: bool = False) -> ComparisonOut:
    base = db.get(Commit, comp.baseline_commit_id)
    curr = db.get(Commit, comp.current_commit_id)
    origins = list(
        db.scalars(
            select(OriginCandidate)
            .where(OriginCandidate.comparison_id == comp.id)
            .order_by(OriginCandidate.rank.asc())
        )
    )
    diffs = (
        compute_file_diffs(db, baseline_commit=base, current_commit=curr)
        if include_diffs and base is not None and curr is not None
        else []
    )
    return ComparisonOut(
        id=comp.id,
        repository_id=comp.repository_id,
        baseline_commit_id=comp.baseline_commit_id,
        baseline_sha=base.sha if base else "",
        current_commit_id=comp.current_commit_id,
        current_sha=curr.sha if curr else "",
        environment_compatible=comp.environment_compatible,
        compatibility_notes=comp.compatibility_notes,
        result_summary=comp.result_summary or {},
        file_diffs=diffs,
        origin_candidates=[_serialize_origin(o) for o in origins],
        created_at=comp.created_at,
    )


def _latest_run(db: Session, commit_id: str) -> AnalysisRun | None:
    return db.scalar(
        select(AnalysisRun)
        .where(AnalysisRun.commit_id == commit_id)
        .order_by(desc(AnalysisRun.created_at))
        .limit(1)
    )


# ── Commits ──────────────────────────────────────────────────────────────────


@router.get("/repositories/{repository_id}/commits", response_model=PaginatedResponse)
def list_commits(
    repository_id: str,
    branch: str | None = None,
    q: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> PaginatedResponse:
    auth.require_repo(repository_id)
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise NotFoundError("Repository", repository_id)

    stmt = select(Commit).where(Commit.repository_id == repository_id)
    if branch:
        stmt = stmt.where(Commit.branch_name == branch)
    if q:
        pattern = f"%{q}%"
        stmt = stmt.where(
            (Commit.message.ilike(pattern))
            | (Commit.sha.ilike(pattern))
            | (Commit.author_name.ilike(pattern))
        )
    stmt = stmt.order_by(desc(Commit.committed_at))
    all_commits = list(db.scalars(stmt))
    total = len(all_commits)
    slice_items = all_commits[(page - 1) * page_size : page * page_size]

    items = [
        CommitSummaryOut(
            id=c.id,
            repository_id=c.repository_id,
            branch_name=c.branch_name,
            sha=c.sha,
            short_sha=c.sha[:7],
            parent_shas=c.parent_shas or [],
            author_name=c.author_name,
            author_email=c.author_email,
            message=c.message,
            committed_at=c.committed_at,
            changed_files_count=len(c.changed_files or []),
            latest_analysis=serialize_analysis(db, _latest_run(db, c.id)),
        )
        for c in slice_items
    ]
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/commits/{commit_id}", response_model=CommitDetailOut)
def get_commit(
    commit_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> CommitDetailOut:
    commit = db.get(Commit, commit_id)
    if commit is None:
        raise NotFoundError("Commit", commit_id)
    auth.require_repo(commit.repository_id)

    runs = list(
        db.scalars(
            select(AnalysisRun).where(AnalysisRun.commit_id == commit.id).order_by(desc(AnalysisRun.created_at))
        )
    )
    latest = runs[0] if runs else None
    file_revs = list(
        db.scalars(select(FileRevision).where(FileRevision.commit_id == commit.id).order_by(FileRevision.path))
    )
    test_runs = list(
        db.scalars(select(TestRun).where(TestRun.commit_id == commit.id).order_by(desc(TestRun.recorded_at)))
    )
    findings = (
        list(db.scalars(select(Finding).where(Finding.analysis_id == latest.id)))
        if latest
        else []
    )
    explanation = (
        db.scalar(
            select(Explanation)
            .where(Explanation.analysis_id == latest.id, Explanation.finding_id.is_(None))
            .order_by(desc(Explanation.created_at))
            .limit(1)
        )
        if latest
        else None
    )

    return CommitDetailOut(
        id=commit.id,
        repository_id=commit.repository_id,
        branch_name=commit.branch_name,
        sha=commit.sha,
        short_sha=commit.sha[:7],
        parent_shas=commit.parent_shas or [],
        author_name=commit.author_name,
        author_email=commit.author_email,
        message=commit.message,
        committed_at=commit.committed_at,
        changed_files_count=len(commit.changed_files or []),
        latest_analysis=serialize_analysis(db, latest),
        changed_files=commit.changed_files or [],
        file_revisions=[
            FileRevisionOut(
                id=fr.id,
                path=fr.path,
                change_status=fr.change_status,
                previous_path=fr.previous_path,
                language=fr.language,
                content_hash=fr.content_hash,
                additions=fr.additions,
                deletions=fr.deletions,
                patch=fr.patch,
                parse_status=fr.parse_status,
                parser_engine=fr.parser_engine,
                error_message=fr.error_message,
                symbols=[SymbolOut.model_validate(s) for s in fr.symbols],
            )
            for fr in file_revs
        ],
        analyses=[serialize_analysis(db, r) for r in runs if r is not None],  # type: ignore[misc]
        test_runs=[_serialize_test_run(tr) for tr in test_runs],
        findings=[_serialize_finding(f) for f in findings],
        explanation=ExplanationOut.model_validate(explanation) if explanation else None,
    )


# ── Analyses ─────────────────────────────────────────────────────────────────


@router.post("/commits/{commit_id}/analyses", response_model=AnalysisTriggerResponse, status_code=202)
def trigger_analysis(
    commit_id: str,
    body: AnalysisTriggerRequest = AnalysisTriggerRequest(),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> AnalysisTriggerResponse:
    commit = db.get(Commit, commit_id)
    if commit is None:
        raise NotFoundError("Commit", commit_id)
    auth.require_repo(commit.repository_id)

    # Prevent duplicate concurrent queued/running analysis unless forced
    if not body.force:
        active = db.scalar(
            select(AnalysisRun)
            .where(AnalysisRun.commit_id == commit.id, AnalysisRun.status.in_(["queued", "running"]))
            .order_by(desc(AnalysisRun.created_at))
            .limit(1)
        )
        if active is not None:
            return AnalysisTriggerResponse(
                analysis_id=active.id,
                job_id=active.celery_task_id,
                status=active.status,
                status_url=f"/v1/analyses/{active.id}",
                deduplicated=True,
            )

    prev_attempts = db.scalar(select(func.max(AnalysisRun.attempt)).where(AnalysisRun.commit_id == commit.id)) or 0
    baseline_id = body.baseline_commit_id
    if not baseline_id:
        base_c = select_baseline_commit(db, commit)
        baseline_id = base_c.id if base_c else None

    analysis = AnalysisRun(
        commit_id=commit.id,
        baseline_commit_id=baseline_id,
        status="queued",
        analyzer_version="pending",
        attempt=prev_attempts + 1,
        stage="queued",
    )
    db.add(analysis)
    db.commit()
    db.refresh(analysis)

    dispatch = _get_dispatch_fn()
    job_id = dispatch(analysis.id, body.generate_ai_explanation) if dispatch else None
    if job_id:
        analysis.celery_task_id = job_id
        db.commit()
        db.refresh(analysis)

    return AnalysisTriggerResponse(
        analysis_id=analysis.id,
        job_id=job_id,
        status=analysis.status,
        status_url=f"/v1/analyses/{analysis.id}",
    )


@router.get("/analyses/{analysis_id}", response_model=AnalysisRunOut)
def get_analysis(
    analysis_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> AnalysisRunOut:
    run = db.get(AnalysisRun, analysis_id)
    if run is None:
        raise NotFoundError("AnalysisRun", analysis_id)
    auth.require_repo(run.commit.repository_id)
    result = serialize_analysis(db, run)
    assert result is not None
    return result


@router.get("/analyses/{analysis_id}/findings", response_model=PaginatedResponse)
def get_analysis_findings(
    analysis_id: str,
    category: str | None = None,
    priority: str | None = None,
    confidence: str | None = None,
    review_status: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> PaginatedResponse:
    run = db.get(AnalysisRun, analysis_id)
    if run is None:
        raise NotFoundError("AnalysisRun", analysis_id)
    auth.require_repo(run.commit.repository_id)

    stmt = select(Finding).where(Finding.analysis_id == analysis_id)
    if category:
        stmt = stmt.where(Finding.category == category)
    if priority:
        stmt = stmt.where(Finding.priority == priority)
    if confidence:
        stmt = stmt.where(Finding.confidence == confidence)
    if review_status:
        stmt = stmt.where(Finding.review_status == review_status)
    all_items = list(db.scalars(stmt.order_by(Finding.created_at.asc())))
    total = len(all_items)
    page_items = all_items[(page - 1) * page_size : page * page_size]
    return PaginatedResponse(
        items=[_serialize_finding(f) for f in page_items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/analyses/{analysis_id}/tests", response_model=list[TestRunOut])
def get_analysis_tests(
    analysis_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> list[TestRunOut]:
    run = db.get(AnalysisRun, analysis_id)
    if run is None:
        raise NotFoundError("AnalysisRun", analysis_id)
    auth.require_repo(run.commit.repository_id)
    test_runs = list(
        db.scalars(select(TestRun).where(TestRun.commit_id == run.commit_id).order_by(desc(TestRun.recorded_at)))
    )
    return [_serialize_test_run(tr) for tr in test_runs]


@router.post("/commits/{commit_id}/tests", response_model=TestRunOut, status_code=201)
def import_commit_tests(
    commit_id: str,
    body: TestRunImportRequest,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> TestRunOut:
    commit = db.get(Commit, commit_id)
    if commit is None:
        raise NotFoundError("Commit", commit_id)
    auth.require_repo(commit.repository_id)
    run = import_test_run(
        db,
        commit=commit,
        provider_run_id=body.provider_run_id,
        attempt=body.attempt,
        environment=body.environment,
        results=[r.model_dump() for r in body.results],
        recorded_at=body.recorded_at,
    )
    # Reconcile comparison against baseline automatically when delayed CI arrives
    baseline = select_baseline_commit(db, commit)
    if baseline is not None:
        comp = compare_commits(db, baseline_commit=baseline, current_commit=commit, persist=True)
        compute_origin_candidates_for_comparison(db, comp)
    return _serialize_test_run(run)


@router.post("/commits/{commit_id}/tests/junit", response_model=TestRunOut, status_code=201)
async def import_commit_junit(
    commit_id: str,
    request: Request,
    provider_run_id: str = Query(...),
    attempt: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> TestRunOut:
    commit = db.get(Commit, commit_id)
    if commit is None:
        raise NotFoundError("Commit", commit_id)
    auth.require_repo(commit.repository_id)
    raw = (await request.body()).decode("utf-8", errors="replace")
    try:
        parsed = parse_junit_xml(raw)
    except Exception as exc:
        raise AppError("invalid_junit", f"Could not parse JUnit XML: {exc}", status_code=400) from exc
    run = import_test_run(db, commit=commit, provider_run_id=provider_run_id, attempt=attempt, results=parsed)
    baseline = select_baseline_commit(db, commit)
    if baseline is not None:
        comp = compare_commits(db, baseline_commit=baseline, current_commit=commit, persist=True)
        compute_origin_candidates_for_comparison(db, comp)
    return _serialize_test_run(run)


# ── Findings ─────────────────────────────────────────────────────────────────


@router.get("/repositories/{repository_id}/findings", response_model=PaginatedResponse)
def list_repository_findings(
    repository_id: str,
    branch: str | None = None,
    category: str | None = None,
    priority: str | None = None,
    confidence: str | None = None,
    review_status: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> PaginatedResponse:
    auth.require_repo(repository_id)
    latest_ids = latest_analysis_ids_for_repo(db, repository_id, branch=branch)
    if not latest_ids:
        return PaginatedResponse(items=[], total=0, page=page, page_size=page_size)
    stmt = select(Finding).where(Finding.analysis_id.in_(latest_ids))
    if category:
        stmt = stmt.where(Finding.category == category)
    if priority:
        stmt = stmt.where(Finding.priority == priority)
    if confidence:
        stmt = stmt.where(Finding.confidence == confidence)
    if review_status:
        stmt = stmt.where(Finding.review_status == review_status)
    all_items = list(db.scalars(stmt.order_by(desc(Finding.created_at))))
    total = len(all_items)
    slice_items = all_items[(page - 1) * page_size : page * page_size]
    return PaginatedResponse(
        items=[_serialize_finding(f) for f in slice_items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/findings/{finding_id}", response_model=dict[str, Any])
def get_finding(
    finding_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    finding = db.get(Finding, finding_id)
    if finding is None:
        raise NotFoundError("Finding", finding_id)
    auth.require_repo(finding.analysis.commit.repository_id)
    origins = list(
        db.scalars(
            select(OriginCandidate)
            .where(OriginCandidate.finding_id == finding.id)
            .order_by(OriginCandidate.rank.asc())
        )
    )
    feedback = list(
        db.scalars(select(Feedback).where(Feedback.finding_id == finding.id).order_by(desc(Feedback.created_at)))
    )
    return {
        "finding": _serialize_finding(finding).model_dump(mode="json"),
        "origin_candidates": [_serialize_origin(o).model_dump(mode="json") for o in origins],
        "feedback": [FeedbackOut.model_validate(fb).model_dump(mode="json") for fb in feedback],
    }


@router.patch("/findings/{finding_id}/review", response_model=FindingOut)
def review_finding(
    finding_id: str,
    body: FindingReviewRequest,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> FindingOut:
    finding = db.get(Finding, finding_id)
    if finding is None:
        raise NotFoundError("Finding", finding_id)
    auth.require_repo(finding.analysis.commit.repository_id)
    finding.review_status = body.disposition
    db.add(
        Feedback(
            finding_id=finding.id,
            user_ref=body.user_ref,
            disposition=body.disposition,
            note=body.note,
        )
    )
    db.commit()
    db.refresh(finding)
    return _serialize_finding(finding)


@router.get("/findings/{finding_id}/explanation", response_model=ExplanationOut)
def get_finding_explanation(
    finding_id: str,
    generate_if_missing: bool = Query(default=True),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> ExplanationOut:
    finding = db.get(Finding, finding_id)
    if finding is None:
        raise NotFoundError("Finding", finding_id)
    auth.require_repo(finding.analysis.commit.repository_id)
    exp = db.scalar(
        select(Explanation)
        .where(Explanation.finding_id == finding.id)
        .order_by(desc(Explanation.created_at))
        .limit(1)
    )
    if exp is None and generate_if_missing:
        exp = generate_explanation(
            db,
            analysis=finding.analysis,
            findings=list(finding.analysis.findings),
            target_finding=finding,
        )
    if exp is None:
        raise NotFoundError("Explanation", finding_id)
    return ExplanationOut.model_validate(exp)


@router.patch("/origin-candidates/{candidate_id}", response_model=OriginCandidateOut)
def validate_origin_candidate(
    candidate_id: str,
    body: OriginValidationRequest,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> OriginCandidateOut:
    oc = db.get(OriginCandidate, candidate_id)
    if oc is None:
        raise NotFoundError("OriginCandidate", candidate_id)
    auth.require_repo(oc.candidate_commit.repository_id)
    oc.validation_status = body.validation_status
    db.commit()
    db.refresh(oc)
    return _serialize_origin(oc)


# ── Comparisons & Regressions ────────────────────────────────────────────────


@router.get("/comparisons", response_model=ComparisonOut)
def get_comparison(
    baseline_commit_id: str = Query(...),
    current_commit_id: str = Query(...),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> ComparisonOut:
    base = db.get(Commit, baseline_commit_id)
    if base is None:
        raise NotFoundError("Commit", baseline_commit_id)
    curr = db.get(Commit, current_commit_id)
    if curr is None:
        raise NotFoundError("Commit", current_commit_id)
    auth.require_repo(base.repository_id)
    if base.repository_id != curr.repository_id:
        raise AppError("cross_repo_comparison", "Cannot compare commits from different repositories.", status_code=400)
    comp = compare_commits(db, baseline_commit=base, current_commit=curr, persist=True)
    compute_origin_candidates_for_comparison(db, comp)
    return _serialize_comparison(db, comp, include_diffs=True)


@router.post("/commits/{commit_id}/tests/sync-github", tags=["intelligence"])
def sync_commit_github_actions_tests(
    commit_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """Poll GitHub Actions workflow runs and artifacts to attach CI test results automatically."""
    commit = db.get(Commit, commit_id)
    if commit is None:
        raise NotFoundError("Commit", commit_id)
    auth.require_repo(commit.repository_id)
    return sync_github_actions_test_runs(db, commit)


@router.get("/repositories/{repository_id}/regressions", response_model=list[ComparisonOut])
def list_regressions(
    repository_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> list[ComparisonOut]:
    auth.require_repo(repository_id)
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise NotFoundError("Repository", repository_id)
    comps = list(
        db.scalars(
            select(Comparison)
            .where(Comparison.repository_id == repository_id)
            .order_by(desc(Comparison.created_at))
        )
    )
    return [_serialize_comparison(db, c) for c in comps]


# ── Reports ──────────────────────────────────────────────────────────────────


@router.get("/repositories/{repository_id}/reports", response_model=ReportOut)
def get_repository_report(
    repository_id: str,
    period_start: datetime | None = None,
    period_end: datetime | None = None,
    branch: str | None = None,
    contributor: str | None = None,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> ReportOut:
    auth.require_repo(repository_id)
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise NotFoundError("Repository", repository_id)
    report = generate_repository_report(
        db,
        repo=repo,
        period_start=period_start,
        period_end=period_end,
        branch=branch,
        contributor=contributor,
    )
    return ReportOut(**report)


@router.get("/ai/status", tags=["ai"])
def ai_runtime_status(
    db: Session = Depends(get_db),
    _auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """Return local LLM runtime health, configured model, and last inference status (no secrets)."""
    return get_ai_status(db=db)


# ── GitHub Webhook Events ────────────────────────────────────────────────────


@router.post("/events/github")
async def github_webhook(
    request: Request,
    x_github_event: str = Header(default="push"),
    x_github_delivery: str | None = Header(default=None),
    x_hub_signature_256: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    raw_body = await request.body()
    settings = get_settings()
    if (settings.github_webhook_secret or settings.app_env != "development") and not verify_webhook_signature(
        raw_body, x_hub_signature_256, settings.github_webhook_secret
    ):
        raise UnauthorizedError("Invalid GitHub webhook HMAC signature.")
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise AppError("invalid_json", f"Invalid JSON payload: {exc}", status_code=400) from exc

    delivery_id = x_github_delivery or payload.get("delivery_id")
    if not delivery_id:
        raise AppError("missing_delivery_id", "X-GitHub-Delivery header is required.", status_code=400)

    dispatch = _get_dispatch_fn()
    return ingest_push_event(
        db,
        delivery_id=delivery_id,
        event_type=x_github_event,
        payload=payload,
        enqueue_fn=dispatch,
    )


@router.get("/repositories/{repository_id}/deliveries", response_model=list[EventDeliveryOut])
def list_deliveries(
    repository_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> list[EventDeliveryOut]:
    auth.require_repo(repository_id)
    items = list(
        db.scalars(
            select(EventDelivery)
            .where(EventDelivery.repository_id == repository_id)
            .order_by(desc(EventDelivery.received_at))
            .limit(50)
        )
    )
    return [EventDeliveryOut.model_validate(d) for d in items]
