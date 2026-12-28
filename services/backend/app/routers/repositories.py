from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.auth import AuthContext, get_auth_context
from app.database import get_db
from app.errors import ForbiddenError, NotFoundError
from app.models import AnalysisRun, Branch, Commit, Finding, Repository
from app.schemas import (
    AnalysisRunOut,
    BranchOut,
    PaginatedResponse,
    RepositoryConnectRequest,
    RepositoryOut,
    RepositoryUpdateRequest,
)
from app.services.github import connect_repository, disconnect_repository
from app.services.reports import latest_analysis_ids_for_repo

router = APIRouter(prefix="/v1/repositories", tags=["repositories"])


def serialize_analysis(db: Session, run: AnalysisRun | None) -> AnalysisRunOut | None:
    if run is None:
        return None
    findings_count = db.scalar(select(func.count(Finding.id)).where(Finding.analysis_id == run.id)) or 0
    return AnalysisRunOut(
        id=run.id,
        commit_id=run.commit_id,
        baseline_commit_id=run.baseline_commit_id,
        status=run.status,
        analyzer_version=run.analyzer_version,
        attempt=run.attempt,
        retry_count=run.retry_count,
        stage=run.stage,
        partial_notes=run.partial_notes or [],
        error_summary=run.error_summary,
        duration_ms=run.duration_ms,
        started_at=run.started_at,
        completed_at=run.completed_at,
        created_at=run.created_at,
        findings_count=findings_count,
    )


def serialize_repo(db: Session, repo: Repository) -> RepositoryOut:
    latest_run = db.scalar(
        select(AnalysisRun)
        .join(Commit, AnalysisRun.commit_id == Commit.id)
        .where(Commit.repository_id == repo.id)
        .order_by(desc(AnalysisRun.created_at))
        .limit(1)
    )
    latest_ids = latest_analysis_ids_for_repo(db, repo.id)
    open_findings = (
        db.scalar(
            select(func.count(Finding.id)).where(
                Finding.analysis_id.in_(latest_ids),
                Finding.review_status == "open",
            )
        )
        or 0
        if latest_ids
        else 0
    )
    branches = list(db.scalars(select(Branch).where(Branch.repository_id == repo.id).order_by(Branch.name)))
    return RepositoryOut(
        id=repo.id,
        provider=repo.provider,
        provider_repo_id=repo.provider_repo_id,
        owner=repo.owner,
        name=repo.name,
        full_name=f"{repo.owner}/{repo.name}",
        default_branch=repo.default_branch,
        monitoring_enabled=repo.monitoring_enabled,
        connection_status=repo.connection_status,
        last_synced_at=repo.last_synced_at,
        last_error=repo.last_error,
        analysis_config=repo.analysis_config or {},
        created_at=repo.created_at,
        updated_at=repo.updated_at,
        branch_count=len(branches),
        open_findings_count=open_findings,
        latest_analysis=serialize_analysis(db, latest_run),
        branches=[BranchOut.model_validate(b) for b in branches],
    )


@router.get("", response_model=PaginatedResponse)
def list_repositories(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> PaginatedResponse:
    stmt = select(Repository).order_by(Repository.owner, Repository.name)
    if not auth.allow_all:
        if not auth.allowed_repository_ids:
            return PaginatedResponse(items=[], total=0, page=page, page_size=page_size)
        stmt = stmt.where(Repository.id.in_(auth.allowed_repository_ids))
    all_repos = list(db.scalars(stmt))
    total = len(all_repos)
    start = (page - 1) * page_size
    page_items = all_repos[start : start + page_size]
    return PaginatedResponse(
        items=[serialize_repo(db, r) for r in page_items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/connect", response_model=RepositoryOut, status_code=201)
def connect_repo_endpoint(
    body: RepositoryConnectRequest,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> RepositoryOut:
    if not auth.allow_all:
        raise ForbiddenError("Only full-access tokens can connect repositories.")
    repo = connect_repository(
        db,
        owner=body.owner,
        name=body.name,
        provider_repo_id=body.provider_repo_id,
        installation_id=body.installation_id,
        default_branch=body.default_branch,
        monitored_branches=body.monitored_branches,
        sync_from_github=body.sync_from_github,
    )
    return serialize_repo(db, repo)


@router.get("/{repository_id}", response_model=RepositoryOut)
def get_repository(
    repository_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> RepositoryOut:
    auth.require_repo(repository_id)
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise NotFoundError("Repository", repository_id)
    return serialize_repo(db, repo)


@router.patch("/{repository_id}", response_model=RepositoryOut)
def update_repository(
    repository_id: str,
    body: RepositoryUpdateRequest,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> RepositoryOut:
    auth.require_repo(repository_id)
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise NotFoundError("Repository", repository_id)

    if body.monitoring_enabled is not None:
        repo.monitoring_enabled = body.monitoring_enabled
    if body.default_branch is not None:
        repo.default_branch = body.default_branch
    if body.analysis_config is not None:
        repo.analysis_config = {**(repo.analysis_config or {}), **body.analysis_config}
    if body.monitored_branches is not None:
        selected = set(body.monitored_branches)
        existing = {b.name: b for b in repo.branches}
        for b in repo.branches:
            b.monitoring_enabled = b.name in selected
        for name in selected:
            if name not in existing:
                db.add(
                    Branch(
                        repository_id=repo.id,
                        name=name,
                        is_default=(name == repo.default_branch),
                        monitoring_enabled=True,
                    )
                )
    db.commit()
    db.refresh(repo)
    return serialize_repo(db, repo)


@router.delete("/{repository_id}", response_model=RepositoryOut)
def disconnect_repository_endpoint(
    repository_id: str,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> RepositoryOut:
    auth.require_repo(repository_id)
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise NotFoundError("Repository", repository_id)
    disconnected = disconnect_repository(db, repo)
    return serialize_repo(db, disconnected)
