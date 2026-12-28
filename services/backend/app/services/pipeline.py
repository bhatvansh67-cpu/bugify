from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import AnalysisRun, Commit, FileRevision, Finding
from app.ai import LocalLLMProvider, generate_explanation
from app.services.analyzer import run_analysis_for_commit
from app.services.context_engine import index_commit_files
from app.services.origin_tracker import (
    compute_origin_candidates_for_comparison,
    compute_origin_candidates_for_finding,
)
from app.services.regression import compare_commits, select_baseline_commit

logger = logging.getLogger(__name__)


def run_analysis_pipeline(
    db: Session,
    analysis_id: str,
    *,
    generate_ai: bool = True,
    llm_provider: LocalLLMProvider | None = None,
) -> AnalysisRun:
    """Execute the full idempotent analysis pipeline for a queued/retrying AnalysisRun."""
    t0 = time.monotonic()
    analysis = db.get(AnalysisRun, analysis_id)
    if analysis is None:
        raise ValueError(f"AnalysisRun '{analysis_id}' not found.")

    commit = db.get(Commit, analysis.commit_id)
    if commit is None:
        analysis.status = "failed"
        analysis.error_summary = "Associated commit no longer exists."
        analysis.completed_at = datetime.now(timezone.utc)
        db.commit()
        return analysis

    # Idempotency guard: if already completed, skip re-execution
    if analysis.status == "completed":
        return analysis

    analysis.status = "running"
    analysis.started_at = analysis.started_at or datetime.now(timezone.utc)
    analysis.stage = "indexing_context"
    analysis.error_summary = None
    notes: list[str] = []
    db.commit()

    log_extra = {
        "repository_id": commit.repository_id,
        "commit_id": commit.id,
        "commit_sha": commit.sha,
        "analysis_id": analysis.id,
        "retry_count": analysis.retry_count,
    }
    logger.info("Analysis pipeline started", extra={**log_extra, "job_status": "running"})

    try:
        # 1. Index code context (Tree-sitter + cache reuse)
        ctx_stats = index_commit_files(db, commit.id)
        if ctx_stats["unsupported"] > 0:
            notes.append(f"{ctx_stats['unsupported']} file(s) outside supported languages or without content.")
        if ctx_stats["errors"] > 0:
            notes.append(f"{ctx_stats['errors']} file(s) encountered syntax/parse errors.")

        # 2. Clear previous findings only for *this* analysis run (idempotent retries)
        db.execute(delete(Finding).where(Finding.analysis_id == analysis.id))
        db.flush()

        analysis.stage = "static_analysis"
        db.commit()

        files = list(db.scalars(select(FileRevision).where(FileRevision.commit_id == commit.id)))
        findings, analyzer_version, analyzer_notes = run_analysis_for_commit(db, analysis.id, files)
        analysis.analyzer_version = analyzer_version
        notes.extend(analyzer_notes)

        # 3. Compute finding origin candidates
        analysis.stage = "origin_tracking"
        db.commit()
        for f in findings[:15]:
            compute_origin_candidates_for_finding(db, f)

        # 4. Compare against baseline commit (findings + tests)
        analysis.stage = "comparing_baseline"
        db.commit()
        baseline = (
            db.get(Commit, analysis.baseline_commit_id)
            if analysis.baseline_commit_id
            else select_baseline_commit(db, commit)
        )
        if baseline is not None:
            analysis.baseline_commit_id = baseline.id
            comp = compare_commits(db, baseline_commit=baseline, current_commit=commit, persist=True)
            compute_origin_candidates_for_comparison(db, comp)
            if (comp.result_summary or {}).get("uncertain"):
                notes.append(comp.compatibility_notes or "Baseline test comparison is uncertain.")

        # 5. Generate evidence-grounded AI explanation (failures degrade gracefully)
        if generate_ai:
            analysis.stage = "ai_explanation"
            db.commit()
            exp = generate_explanation(db, analysis=analysis, findings=findings, provider=llm_provider)
            if exp.status == "unavailable":
                notes.append("Local AI runtime or model unavailable; deterministic evidence summary stored.")
            elif exp.status == "failed":
                notes.append(f"Local AI explanation failed ({exp.error_message}); deterministic summary preserved.")

        has_partial = any(
            marker in " ".join(notes).lower()
            for marker in ("failed", "unsupported", "parse errors", "uncertain", "unavailable", "outside supported")
        )
        # Keep status 'completed' when analysis succeeded cleanly even if docs/README were unsupported
        real_partial = any(
            marker in " ".join(notes).lower()
            for marker in ("analyzer", "parse errors", "explanation failed")
        )
        analysis.status = "partial" if (real_partial and has_partial) else "completed"
        analysis.stage = "done"
        analysis.partial_notes = notes
        analysis.completed_at = datetime.now(timezone.utc)
        analysis.duration_ms = int((time.monotonic() - t0) * 1000)
        db.commit()
        db.refresh(analysis)

        logger.info(
            "Analysis pipeline finished",
            extra={**log_extra, "job_status": analysis.status, "duration_ms": analysis.duration_ms},
        )
        return analysis
    except Exception as exc:
        analysis.status = "failed"
        analysis.stage = "error"
        analysis.error_summary = str(exc)[:1000]
        analysis.partial_notes = notes
        analysis.completed_at = datetime.now(timezone.utc)
        analysis.duration_ms = int((time.monotonic() - t0) * 1000)
        db.commit()
        logger.error("Analysis pipeline failed", extra={**log_extra, "job_status": "failed"}, exc_info=True)
        raise
