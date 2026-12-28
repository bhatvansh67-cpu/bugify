from __future__ import annotations

from sqlalchemy import delete, desc, select
from sqlalchemy.orm import Session

from app.models import Commit, Comparison, Finding, OriginCandidate


def _score_commit_candidate(
    commit: Commit,
    *,
    target_files: set[str],
    target_symbol: str | None,
    has_test_regression: bool,
    is_current: bool,
) -> tuple[int, list[str], str | None]:
    score = 0
    reasons: list[str] = []
    matched_file: str | None = None

    changed_paths = {f.get("path") for f in (commit.changed_files or []) if f.get("path")}
    file_overlap = sorted(changed_paths & target_files)
    if file_overlap:
        matched_file = file_overlap[0]
        score += 50
        reasons.append(f"Modified relevant file(s): {', '.join(file_overlap[:3])}")

    if target_symbol:
        for f in commit.changed_files or []:
            patch = f.get("patch") or ""
            if target_symbol in patch or target_symbol in (commit.message or ""):
                score += 30
                reasons.append(f"Symbol '{target_symbol}' appears in commit diff/message")
                matched_file = matched_file or f.get("path")
                break

    if has_test_regression and is_current and file_overlap:
        score += 20
        reasons.append("Coincides with passing-to-failing test transition")

    if is_current and not file_overlap and not target_symbol:
        score += 5
        reasons.append("Latest analyzed commit; no direct file overlap detected")

    return score, reasons, matched_file


def _confidence_from_score(score: int, has_overlap: bool) -> str:
    if score >= 80:
        return "high"
    if score >= 50:
        return "medium"
    if has_overlap:
        return "low"
    return "uncertain"


def compute_origin_candidates_for_finding(db: Session, finding: Finding, max_candidates: int = 5) -> list[OriginCandidate]:
    """Rank historical commits likely to have introduced a finding."""
    current_commit = finding.analysis.commit
    history = list(
        db.scalars(
            select(Commit)
            .where(
                Commit.repository_id == current_commit.repository_id,
                Commit.committed_at <= current_commit.committed_at,
            )
            .order_by(desc(Commit.committed_at))
            .limit(20)
        )
    )

    scored: list[tuple[int, Commit, list[str], str | None]] = []
    for c in history:
        score, reasons, matched_file = _score_commit_candidate(
            c,
            target_files={finding.file_path},
            target_symbol=finding.symbol_name,
            has_test_regression=False,
            is_current=(c.id == current_commit.id),
        )
        if score > 0:
            scored.append((score, c, reasons, matched_file))

    # Preserve human validations if re-running
    prev_validations = {
        oc.candidate_commit_id: oc.validation_status
        for oc in db.scalars(select(OriginCandidate).where(OriginCandidate.finding_id == finding.id))
        if oc.validation_status != "unvalidated"
    }
    db.execute(delete(OriginCandidate).where(OriginCandidate.finding_id == finding.id))

    if not scored:
        oc = OriginCandidate(
            finding_id=finding.id,
            candidate_commit_id=current_commit.id,
            file_path=finding.file_path,
            symbol_name=finding.symbol_name,
            rank=1,
            confidence="uncertain",
            evidence="Insufficient historical commit overlap found for this file/symbol.",
            explanation="Uncertainty: no prior commit in retained history clearly touched the flagged location.",
            validation_status=prev_validations.get(current_commit.id, "unvalidated"),
        )
        db.add(oc)
        db.commit()
        return [oc]

    scored.sort(key=lambda item: (item[0], item[1].committed_at), reverse=True)
    created: list[OriginCandidate] = []
    for rank, (score, commit, reasons, matched_file) in enumerate(scored[:max_candidates], start=1):
        confidence = _confidence_from_score(score, bool(matched_file))
        evidence_text = "; ".join(reasons)
        explanation = (
            f"Commit {commit.sha[:7]} ('{commit.message.splitlines()[0][:80]}') ranked #{rank} "
            f"(score={score}, confidence={confidence}). Evidence: {evidence_text}."
        )
        oc = OriginCandidate(
            finding_id=finding.id,
            candidate_commit_id=commit.id,
            file_path=matched_file or finding.file_path,
            symbol_name=finding.symbol_name,
            rank=rank,
            confidence=confidence,
            evidence=evidence_text,
            explanation=explanation,
            validation_status=prev_validations.get(commit.id, "unvalidated"),
        )
        db.add(oc)
        created.append(oc)

    db.commit()
    return created


def compute_origin_candidates_for_comparison(db: Session, comparison: Comparison, max_candidates: int = 5) -> list[OriginCandidate]:
    """Identify candidate introducing commits for regressions in a comparison."""
    summary = comparison.result_summary or {}
    transitions = summary.get("test_transitions") or []
    regressed_tests = [t for t in transitions if t.get("classification") in {"regression", "uncertain"} and t.get("current_outcome") == "failed"]

    baseline = db.get(Commit, comparison.baseline_commit_id)
    current = db.get(Commit, comparison.current_commit_id)
    if baseline is None or current is None:
        return []

    # Collect commits between baseline (exclusive) and current (inclusive)
    candidates_pool = list(
        db.scalars(
            select(Commit)
            .where(
                Commit.repository_id == comparison.repository_id,
                Commit.committed_at > baseline.committed_at,
                Commit.committed_at <= current.committed_at,
            )
            .order_by(desc(Commit.committed_at))
            .limit(30)
        )
    )
    if not candidates_pool:
        candidates_pool = [current]

    # Collect relevant files from new findings & changed files in current commit
    target_files: set[str] = set()
    for fc in summary.get("finding_changes") or []:
        if fc.get("status") == "new" and fc.get("file_path"):
            target_files.add(fc["file_path"])
    for cf in current.changed_files or []:
        if cf.get("path"):
            target_files.add(cf["path"])

    regressed_names = [t["stable_test_id"] for t in regressed_tests[:5]]

    prev_validations = {
        oc.candidate_commit_id: oc.validation_status
        for oc in db.scalars(select(OriginCandidate).where(OriginCandidate.comparison_id == comparison.id))
        if oc.validation_status != "unvalidated"
    }
    db.execute(delete(OriginCandidate).where(OriginCandidate.comparison_id == comparison.id))

    if not regressed_tests:
        db.commit()
        return []

    scored: list[tuple[int, Commit, list[str], str | None]] = []
    for c in candidates_pool:
        score, reasons, matched_file = _score_commit_candidate(
            c,
            target_files=target_files,
            target_symbol=None,
            has_test_regression=True,
            is_current=(c.id == current.id),
        )
        if not comparison.environment_compatible:
            score = min(score, 35)
            reasons.append("Environment differences between runs lower confidence")
        scored.append((max(score, 10), c, reasons, matched_file))

    scored.sort(key=lambda item: (item[0], item[1].committed_at), reverse=True)
    created: list[OriginCandidate] = []
    for rank, (score, commit, reasons, matched_file) in enumerate(scored[:max_candidates], start=1):
        confidence = _confidence_from_score(score, bool(matched_file))
        if not comparison.environment_compatible:
            confidence = "uncertain"
        ev = "; ".join(reasons) + (f"; Regressed tests: {', '.join(regressed_names)}" if regressed_names else "")
        explanation = (
            f"Candidate {commit.sha[:7]} ('{commit.message.splitlines()[0][:80]}') ranked #{rank} "
            f"for {len(regressed_tests)} regression(s). Uncertainty remains until validated by a developer."
        )
        oc = OriginCandidate(
            comparison_id=comparison.id,
            candidate_commit_id=commit.id,
            file_path=matched_file,
            rank=rank,
            confidence=confidence,
            evidence=ev,
            explanation=explanation,
            validation_status=prev_validations.get(commit.id, "unvalidated"),
        )
        db.add(oc)
        created.append(oc)

    db.commit()
    return created
