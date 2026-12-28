from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Any

from app.models import Commit
from app.services.github import (
    GitHubAdapter,
    GitHubCommitDetail,
    GitHubRepoMetadata,
    connect_repository,
    ingest_push_event,
    sync_github_actions_test_runs,
)
from app.services.regression import compare_commits, compute_file_diffs


def _make_zip(entries: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    return buf.getvalue()


class FakeActionsGitHubAdapter(GitHubAdapter):
    def __init__(self, runs: list[dict[str, Any]], artifacts: dict[int, list[dict[str, Any]]], zips: dict[int, bytes]):
        self._runs = runs
        self._artifacts = artifacts
        self._zips = zips

    def get_repository(self, owner: str, name: str) -> GitHubRepoMetadata:
        return GitHubRepoMetadata(provider_repo_id="10", owner=owner, name=name, default_branch="main")

    def list_branches(self, owner: str, name: str) -> list[dict[str, Any]]:
        return [{"name": "main", "head_sha": "1" * 40}]

    def get_commit(self, owner: str, name: str, sha: str) -> GitHubCommitDetail:
        return GitHubCommitDetail(sha=sha, parent_shas=[], author_name="Dev", author_email="dev@ex.com", message="m", committed_at=datetime.now(timezone.utc))

    def get_file_content(self, owner: str, name: str, path: str, ref: str) -> str | None:
        return None

    def list_workflow_runs(self, owner: str, name: str, head_sha: str) -> list[dict[str, Any]]:
        return self._runs

    def list_run_artifacts(self, owner: str, name: str, run_id: int | str) -> list[dict[str, Any]]:
        return self._artifacts.get(int(run_id), [])

    def download_artifact_zip(self, owner: str, name: str, artifact_id: int | str) -> bytes | None:
        return self._zips.get(int(artifact_id))


def test_github_actions_poller_imports_junit_and_json_and_reconciles_regression(db_session):
    repo = connect_repository(db_session, owner="acme", name="ci-app", provider_repo_id="700", default_branch="main")
    now = datetime.now(timezone.utc)
    c1_sha = "1" * 40
    c2_sha = "2" * 40

    ingest_push_event(
        db_session,
        delivery_id="ci-d1",
        event_type="push",
        payload={
            "ref": "refs/heads/main",
            "before": "0" * 40,
            "after": c1_sha,
            "repository": {"id": 700, "owner": {"login": "acme"}, "name": "ci-app"},
            "commits": [
                {
                    "id": c1_sha,
                    "message": "baseline",
                    "timestamp": (now - timedelta(hours=2)).isoformat(),
                    "author": {"name": "A", "email": "a@ex.com"},
                    "files": [{"path": "mod.py", "status": "added", "content": "def x():\n    return 1\n"}],
                }
            ],
        },
    )
    ingest_push_event(
        db_session,
        delivery_id="ci-d2",
        event_type="push",
        payload={
            "ref": "refs/heads/main",
            "before": c1_sha,
            "after": c2_sha,
            "repository": {"id": 700, "owner": {"login": "acme"}, "name": "ci-app"},
            "commits": [
                {
                    "id": c2_sha,
                    "parents": [c1_sha],
                    "message": "change return value",
                    "timestamp": (now - timedelta(hours=1)).isoformat(),
                    "author": {"name": "A", "email": "a@ex.com"},
                    "files": [{"path": "mod.py", "status": "modified", "content": "def x():\n    return 2\n"}],
                }
            ],
        },
    )

    from sqlalchemy import select

    c1 = db_session.scalar(select(Commit).where(Commit.sha == c1_sha))
    c2 = db_session.scalar(select(Commit).where(Commit.sha == c2_sha))
    assert c1 and c2

    adapter_c1 = FakeActionsGitHubAdapter(
        runs=[{"id": 1001, "status": "completed", "conclusion": "success", "name": "tests", "run_attempt": 1, "head_branch": "main"}],
        artifacts={1001: [{"id": 501, "name": "junit-test-results", "expired": False}]},
        zips={
            501: _make_zip(
                {
                    "junit.xml": """<testsuite name="s">
                        <testcase classname="tests.mod" name="test_x" time="0.02"/>
                    </testsuite>"""
                }
            )
        },
    )
    r1 = sync_github_actions_test_runs(db_session, c1, adapter=adapter_c1)
    assert r1["test_runs_imported"] == 1

    adapter_c2 = FakeActionsGitHubAdapter(
        runs=[
            {"id": 1002, "status": "completed", "conclusion": "failure", "name": "tests", "run_attempt": 1, "head_branch": "main"},
            {"id": 1003, "status": "in_progress", "name": "lint"},
        ],
        artifacts={
            1002: [
                {"id": 502, "name": "test-report-json", "expired": False},
                {"id": 503, "name": "build-dist", "expired": False},  # ignored non-test artifact
            ]
        },
        zips={
            502: _make_zip(
                {
                    "results.json": json.dumps(
                        {"results": [{"stable_test_id": "tests.mod::test_x", "outcome": "failed", "failure_summary": "assert 2 == 1"}]}
                    )
                }
            )
        },
    )
    r2 = sync_github_actions_test_runs(db_session, c2, adapter=adapter_c2)
    assert r2["test_runs_imported"] == 1
    assert r2["skipped_incomplete_runs"] == ["1003"]

    comp = compare_commits(db_session, baseline_commit=c1, current_commit=c2, persist=True)
    assert comp.result_summary["regressions"] == 1

    # Verify full-file unified diff computation for /compare
    diffs = compute_file_diffs(db_session, baseline_commit=c1, current_commit=c2)
    assert len(diffs) == 1
    assert diffs[0]["path"] == "mod.py"
    assert diffs[0]["status"] == "modified"
    assert "-    return 1" in (diffs[0]["patch"] or "")
    assert "+    return 2" in (diffs[0]["patch"] or "")
