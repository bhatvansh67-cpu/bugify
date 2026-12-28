from __future__ import annotations

import logging
from datetime import datetime, timezone

from app.config import get_settings
from app.database import get_session_factory
from app.models import AnalysisRun, Finding
from app.ai import generate_explanation
from app.services.pipeline import run_analysis_pipeline
from worker.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="worker.tasks.ping", queue="ingestion")
def ping(message: str = "pong") -> dict[str, str]:
    """Simple smoke-test task verifying worker execution."""
    return {"status": "ok", "message": message, "timestamp": datetime.now(timezone.utc).isoformat()}


@celery_app.task(
    bind=True,
    name="worker.tasks.sync_github_ci_results",
    queue="ingestion",
    max_retries=3,
    default_retry_delay=10,
)
def sync_github_ci_results(self, commit_id: str) -> dict:
    """Poll GitHub Actions workflow runs & artifacts for a commit."""
    from app.models import Commit
    from app.services.github import sync_github_actions_test_runs

    session_factory = get_session_factory()
    db = session_factory()
    try:
        commit = db.get(Commit, commit_id)
        if commit is None:
            return {"commit_id": commit_id, "status": "missing"}
        return sync_github_actions_test_runs(db, commit)
    except Exception as exc:
        retries = getattr(self.request, "retries", 0)
        if retries < 3 and not celery_app.conf.task_always_eager:
            raise self.retry(exc=exc, countdown=10 * (2 ** retries))
        raise
    finally:
        db.close()


@celery_app.task(
    bind=True,
    name="worker.tasks.run_commit_analysis",
    queue="analysis",
    max_retries=3,
    default_retry_delay=5,
)
def run_commit_analysis(self, analysis_id: str, generate_ai: bool = True) -> dict[str, str]:
    """Execute idempotent commit analysis with bounded exponential backoff on transient failures."""
    settings = get_settings()
    session_factory = get_session_factory()
    db = session_factory()
    try:
        analysis = db.get(AnalysisRun, analysis_id)
        if analysis is None:
            return {"analysis_id": analysis_id, "status": "missing"}
        analysis.celery_task_id = getattr(self.request, "id", None) or analysis.celery_task_id
        analysis.retry_count = getattr(self.request, "retries", 0)
        db.commit()

        result = run_analysis_pipeline(db, analysis_id, generate_ai=generate_ai)
        return {"analysis_id": result.id, "status": result.status}
    except Exception as exc:
        retries = getattr(self.request, "retries", 0)
        max_retries = settings.analysis_max_retries
        logger.warning(
            "Analysis task failed; evaluating retry",
            extra={"analysis_id": analysis_id, "retry_count": retries, "job_status": "retrying"},
        )
        if retries < max_retries and not celery_app.conf.task_always_eager:
            backoff = settings.analysis_retry_backoff_seconds * (2 ** retries)
            raise self.retry(exc=exc, countdown=backoff)
        raise
    finally:
        db.close()


@celery_app.task(bind=True, name="worker.tasks.generate_ai_explanation_task", queue="ai", max_retries=2)
def generate_ai_explanation_task(self, analysis_id: str, finding_id: str | None = None) -> dict[str, str]:
    session_factory = get_session_factory()
    db = session_factory()
    try:
        analysis = db.get(AnalysisRun, analysis_id)
        if analysis is None:
            return {"analysis_id": analysis_id, "status": "missing"}
        findings = list(analysis.findings)
        target = db.get(Finding, finding_id) if finding_id else None
        exp = generate_explanation(db, analysis=analysis, findings=findings, target_finding=target)
        return {"explanation_id": exp.id, "status": exp.status}
    finally:
        db.close()


def enqueue_analysis(analysis_id: str, generate_ai: bool = True) -> str | None:
    """Dispatch analysis task via Celery broker (or inline when CELERY_TASK_ALWAYS_EAGER=true)."""
    settings = get_settings()
    if settings.celery_task_always_eager:
        session_factory = get_session_factory()
        db = session_factory()
        try:
            run_analysis_pipeline(db, analysis_id, generate_ai=generate_ai)
        finally:
            db.close()
        return f"eager:{analysis_id}"
    try:
        async_res = run_commit_analysis.delay(analysis_id, generate_ai)
        return str(async_res.id)
    except Exception as exc:
        logger.warning(
            "Celery broker unavailable; analysis remains queued for worker pickup",
            extra={"analysis_id": analysis_id, "event": str(exc)},
        )
        return None
