from __future__ import annotations

import difflib
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models import AnalysisRun, Commit, Comparison, FileRevision, Finding, TestResult, TestRun


def parse_junit_xml(xml_text: str) -> list[dict[str, Any]]:
    """Parse standard JUnit XML into normalized test result dicts."""
    root = ET.fromstring(xml_text)
    cases: list[dict[str, Any]] = []
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    if not suites and root.tag == "testsuites":
        suites = list(root.findall("testsuite"))
    for suite in suites:
        for tc in suite.findall("testcase"):
            classname = tc.attrib.get("classname", "").strip()
            name = tc.attrib.get("name", "").strip()
            stable_id = f"{classname}::{name}" if classname else name
            time_raw = tc.attrib.get("time")
            duration_ms = int(float(time_raw) * 1000) if time_raw else None
            failure = tc.find("failure")
            error = tc.find("error")
            skipped = tc.find("skipped")
            if failure is not None:
                outcome = "failed"
                summary = (failure.attrib.get("message") or failure.text or "Test failed").strip()[:500]
            elif error is not None:
                outcome = "failed"
                summary = (error.attrib.get("message") or error.text or "Test error").strip()[:500]
            elif skipped is not None:
                outcome = "skipped"
                summary = (skipped.attrib.get("message") or skipped.text or "Skipped").strip()[:300]
            else:
                outcome = "passed"
                summary = None
            cases.append(
                {
                    "stable_test_id": stable_id,
                    "outcome": outcome,
                    "duration_ms": duration_ms,
                    "failure_summary": summary,
                }
            )
    return cases


def import_test_run(
    db: Session,
    *,
    commit: Commit,
    provider_run_id: str,
    attempt: int = 1,
    environment: dict[str, str] | None = None,
    results: list[dict[str, Any]] | None = None,
    recorded_at: datetime | None = None,
) -> TestRun:
    """Attach or update a CI test run on a commit idempotently."""
    existing = db.scalar(
        select(TestRun).where(
            TestRun.commit_id == commit.id,
            TestRun.provider_run_id == provider_run_id,
            TestRun.attempt == attempt,
        )
    )
    items = results or []
    outcomes = {r["outcome"] for r in items}
    if not items:
        overall = "missing"
    elif "failed" in outcomes:
        overall = "failed"
    elif "flaky" in outcomes:
        overall = "flaky"
    elif outcomes == {"skipped"}:
        overall = "skipped"
    else:
        overall = "passed"

    if existing is None:
        run = TestRun(
            commit_id=commit.id,
            provider_run_id=provider_run_id,
            attempt=attempt,
            outcome=overall,
            environment=environment or {},
            missing_tests=(len(items) == 0),
            recorded_at=recorded_at or datetime.now(timezone.utc),
        )
        db.add(run)
        db.flush()
    else:
        run = existing
        run.outcome = overall
        run.environment = environment or run.environment
        run.missing_tests = len(items) == 0

    existing_results = {r.stable_test_id: r for r in run.results}
    for item in items:
        tid = item["stable_test_id"]
        if tid in existing_results:
            existing_results[tid].outcome = item["outcome"]
            existing_results[tid].duration_ms = item.get("duration_ms")
            existing_results[tid].failure_summary = item.get("failure_summary")
        else:
            db.add(
                TestResult(
                    test_run_id=run.id,
                    stable_test_id=tid,
                    outcome=item["outcome"],
                    duration_ms=item.get("duration_ms"),
                    failure_summary=item.get("failure_summary"),
                )
            )
    db.commit()
    db.refresh(run)
    return run


def latest_test_run_for_commit(db: Session, commit_id: str) -> TestRun | None:
    return db.scalar(
        select(TestRun)
        .where(TestRun.commit_id == commit_id)
        .order_by(desc(TestRun.recorded_at), desc(TestRun.attempt))
        .limit(1)
    )


def select_baseline_commit(db: Session, commit: Commit) -> Commit | None:
    """Prefer first parent commit if present; otherwise prior commit on same branch/repo."""
    if commit.parent_shas:
        parent = db.scalar(
            select(Commit).where(
                Commit.repository_id == commit.repository_id,
                Commit.sha == commit.parent_shas[0],
            )
        )
        if parent is not None:
            return parent
    return db.scalar(
        select(Commit)
        .where(
            Commit.repository_id == commit.repository_id,
            Commit.id != commit.id,
            Commit.committed_at < commit.committed_at,
        )
        .order_by(desc(Commit.committed_at))
        .limit(1)
    )


def check_environment_compatibility(
    baseline_env: dict[str, str],
    current_env: dict[str, str],
) -> tuple[bool, str | None]:
    if not baseline_env or not current_env:
        return True, None
    diffs: list[str] = []
    for key in sorted(set(baseline_env) & set(current_env)):
        if baseline_env[key] != current_env[key]:
            diffs.append(f"{key}: '{baseline_env[key]}' vs '{current_env[key]}'")
    if diffs:
        return False, "Environment differences detected: " + "; ".join(diffs)
    return True, None


def _latest_findings_for_commit(db: Session, commit_id: str) -> list[Finding]:
    run = db.scalar(
        select(AnalysisRun)
        .where(
            AnalysisRun.commit_id == commit_id,
            AnalysisRun.status.in_(["completed", "partial"]),
        )
        .order_by(desc(AnalysisRun.created_at))
        .limit(1)
    )
    if run is None:
        return []
    return list(db.scalars(select(Finding).where(Finding.analysis_id == run.id)))


def compare_commits(
    db: Session,
    *,
    baseline_commit: Commit,
    current_commit: Commit,
    persist: bool = True,
) -> Comparison:
    """Compare findings and test outcomes between baseline and current commits."""
    # Findings diff using fingerprint fallback to (rule_id, file_path, symbol_name)
    base_findings = _latest_findings_for_commit(db, baseline_commit.id)
    curr_findings = _latest_findings_for_commit(db, current_commit.id)

    def key_for(f: Finding) -> str:
        return f.fingerprint or f"{f.rule_id}:{f.file_path}:{f.symbol_name or ''}"

    base_map = {key_for(f): f for f in base_findings}
    curr_map = {key_for(f): f for f in curr_findings}

    finding_changes: list[dict[str, Any]] = []
    new_count = 0
    resolved_count = 0
    persisted_count = 0

    for k, f in curr_map.items():
        if k not in base_map:
            new_count += 1
            finding_changes.append(
                {
                    "status": "new",
                    "finding_id": f.id,
                    "rule_id": f.rule_id,
                    "file_path": f.file_path,
                    "start_line": f.start_line,
                    "title": f.title,
                    "category": f.category,
                    "priority": f.priority,
                }
            )
        else:
            persisted_count += 1
            finding_changes.append(
                {
                    "status": "persisted",
                    "finding_id": f.id,
                    "rule_id": f.rule_id,
                    "file_path": f.file_path,
                    "start_line": f.start_line,
                    "title": f.title,
                    "category": f.category,
                    "priority": f.priority,
                }
            )

    for k, f in base_map.items():
        if k not in curr_map:
            resolved_count += 1
            finding_changes.append(
                {
                    "status": "resolved",
                    "finding_id": f.id,
                    "rule_id": f.rule_id,
                    "file_path": f.file_path,
                    "start_line": f.start_line,
                    "title": f.title,
                    "category": f.category,
                    "priority": f.priority,
                }
            )

    # Test runs comparison
    base_test = latest_test_run_for_commit(db, baseline_commit.id)
    curr_test = latest_test_run_for_commit(db, current_commit.id)

    env_compatible = True
    compat_notes: str | None = None
    uncertain = False

    if base_test is None or curr_test is None:
        env_compatible = False
        uncertain = True
        compat_notes = "Test results missing for baseline or current commit; regression classification is uncertain."
    else:
        env_compatible, compat_notes = check_environment_compatibility(base_test.environment, curr_test.environment)
        if not env_compatible:
            uncertain = True

    base_results = {r.stable_test_id: r for r in (base_test.results if base_test else [])}
    curr_results = {r.stable_test_id: r for r in (curr_test.results if curr_test else [])}
    all_test_ids = sorted(set(base_results) | set(curr_results))

    transitions: list[dict[str, Any]] = []
    regressions = 0
    fixed_tests = 0
    missing_tests = 0
    skipped_tests = 0
    flaky_tests = 0

    for tid in all_test_ids:
        b = base_results.get(tid)
        c = curr_results.get(tid)
        b_out = b.outcome if b else "missing"
        c_out = c.outcome if c else "missing"

        if b_out == "passed" and c_out == "failed":
            classification = "regression" if env_compatible else "uncertain"
            if env_compatible:
                regressions += 1
        elif b_out == "failed" and c_out == "passed":
            classification = "fixed"
            fixed_tests += 1
        elif c_out == "missing":
            # Critical rule: missing tests are NEVER reported as failures
            classification = "missing"
            missing_tests += 1
        elif c_out == "skipped":
            classification = "skipped"
            skipped_tests += 1
        elif c_out == "flaky" or b_out == "flaky":
            classification = "flaky"
            flaky_tests += 1
        elif b_out == "failed" and c_out == "failed":
            classification = "persistent_failure"
        elif b_out == "missing" and c_out == "failed":
            classification = "uncertain"
        else:
            classification = "unchanged"

        transitions.append(
            {
                "stable_test_id": tid,
                "baseline_outcome": b_out,
                "current_outcome": c_out,
                "classification": classification,
                "failure_summary": c.failure_summary if c else None,
            }
        )

    summary = {
        "new_findings": new_count,
        "resolved_findings": resolved_count,
        "persisted_findings": persisted_count,
        "regressions": regressions,
        "fixed_tests": fixed_tests,
        "missing_tests": missing_tests,
        "skipped_tests": skipped_tests,
        "flaky_tests": flaky_tests,
        "uncertain": uncertain,
        "baseline_test_run_id": base_test.id if base_test else None,
        "current_test_run_id": curr_test.id if curr_test else None,
        "finding_changes": finding_changes,
        "test_transitions": transitions,
    }

    if not persist:
        return Comparison(
            repository_id=current_commit.repository_id,
            baseline_commit_id=baseline_commit.id,
            current_commit_id=current_commit.id,
            environment_compatible=env_compatible,
            compatibility_notes=compat_notes,
            result_summary=summary,
        )

    existing = db.scalar(
        select(Comparison).where(
            Comparison.baseline_commit_id == baseline_commit.id,
            Comparison.current_commit_id == current_commit.id,
        )
    )
    if existing is None:
        comp = Comparison(
            repository_id=current_commit.repository_id,
            baseline_commit_id=baseline_commit.id,
            current_commit_id=current_commit.id,
            environment_compatible=env_compatible,
            compatibility_notes=compat_notes,
            result_summary=summary,
        )
        db.add(comp)
    else:
        comp = existing
        comp.environment_compatible = env_compatible
        comp.compatibility_notes = compat_notes
        comp.result_summary = summary

    db.commit()
    db.refresh(comp)
    return comp


def compute_file_diffs(
    db: Session,
    *,
    baseline_commit: Commit,
    current_commit: Commit,
) -> list[dict[str, Any]]:
    """Build per-file diff context comparing baseline and current FileRevision records."""
    base_revs = {
        fr.path: fr
        for fr in db.scalars(select(FileRevision).where(FileRevision.commit_id == baseline_commit.id))
    }
    curr_revs = {
        fr.path: fr
        for fr in db.scalars(select(FileRevision).where(FileRevision.commit_id == current_commit.id))
    }
    all_paths = sorted(set(base_revs) | set(curr_revs))
    diffs: list[dict[str, Any]] = []
    for path in all_paths:
        b = base_revs.get(path)
        c = curr_revs.get(path)
        if c and not b:
            status = "added"
        elif b and not c:
            status = "removed_from_current"
        elif c and c.change_status == "deleted":
            status = "deleted"
        elif b and c and b.content_hash == c.content_hash:
            status = "unchanged"
        else:
            status = "modified"

        patch: str | None = None
        if b is not None and c is not None and b.content is not None and c.content is not None:
            unified = list(
                difflib.unified_diff(
                    b.content.splitlines(),
                    c.content.splitlines(),
                    fromfile=f"a/{path}",
                    tofile=f"b/{path}",
                    lineterm="",
                )
            )
            patch = "\n".join(unified) if unified else None
        elif c is not None:
            patch = c.patch
            if not patch and c.content is not None and status == "added":
                patch = "\n".join([f"--- /dev/null", f"+++ b/{path}", *[f"+{ln}" for ln in c.content.splitlines()[:200]]])
        elif b is not None:
            patch = b.patch

        diffs.append(
            {
                "path": path,
                "status": status,
                "language": (c.language if c else b.language if b else "unknown"),
                "baseline_hash": b.content_hash[:12] if b else None,
                "current_hash": c.content_hash[:12] if c else None,
                "baseline_content": b.content if b else None,
                "current_content": c.content if c else None,
                "patch": patch,
            }
        )
    return diffs
