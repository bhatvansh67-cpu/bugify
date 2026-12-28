from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

ROOT = Path(__file__).resolve().parents[2]

from app.auth import AuthContext, hash_token
from app.errors import ForbiddenError
from app.models import (
    AccessScope,
    AnalysisRun,
    Commit,
    Finding,
    Repository,
)
from app.ai import (
    LocalLLMProvider,
    ModelInfo,
    RuntimeHealth,
    StructuredGenerationRequest,
    StructuredGenerationResponse,
    TextGenerationRequest,
    TextGenerationResponse,
    generate_explanation,
)
from app.services.context_engine import parse_source
from app.services.github import connect_repository, ingest_push_event, verify_webhook_signature
from app.services.pipeline import run_analysis_pipeline
from app.services.regression import compare_commits, import_test_run, parse_junit_xml
from mcp_server.server import create_mcp_server
from mcp_server.tools import (
    compare_commits_tool,
    get_commit_summary_tool,
    get_finding_explanation_tool,
    get_origin_candidates_tool,
    get_regressions_tool,
    get_repository_report_tool,
    list_findings_tool,
    list_repositories_tool,
)


class FakeLocalProvider(LocalLLMProvider):
    provider_name = "ollama"

    def __init__(self, parsed: dict | None = None, error: Exception | None = None, model_id: str = "qwen2.5-coder:3b"):
        self.parsed = parsed
        self.error = error
        self.model_id = model_id

    def generate_text(self, request: TextGenerationRequest) -> TextGenerationResponse:
        if self.error:
            raise self.error
        return TextGenerationResponse(content=json.dumps(self.parsed or {}), model_id=self.model_id, provider=self.provider_name)

    def generate_structured(self, request: StructuredGenerationRequest) -> StructuredGenerationResponse:
        if self.error:
            raise self.error
        return StructuredGenerationResponse(
            raw_content=json.dumps(self.parsed or {}),
            parsed=self.parsed or {},
            model_id=self.model_id,
            provider=self.provider_name,
            token_usage={"prompt_tokens": 120, "completion_tokens": 80, "total_tokens": 200},
        )

    def check_health(self) -> RuntimeHealth:
        return RuntimeHealth(status="available", provider="ollama", base_url="http://localhost:11434", configured_model=self.model_id, model_available=True)

    def list_available_models(self) -> list[ModelInfo]:
        return [ModelInfo(name=self.model_id)]


def test_health_endpoint(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["database"] == "ok"


def test_alembic_upgrade_head_on_clean_sqlite(tmp_path: Path):
    db_file = tmp_path / "mig.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(ROOT / "services" / "backend" / "alembic.ini"),
            "-x",
            f"db_url={db_url}",
            "upgrade",
            "head",
        ],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_duplicate_commit_constraint_and_reanalysis_history(db_session):
    repo = connect_repository(db_session, owner="org", name="svc", provider_repo_id="gh-1", default_branch="main")
    now = datetime.now(timezone.utc)
    c1 = Commit(
        repository_id=repo.id,
        branch_name="main",
        sha="1" * 40,
        parent_shas=[],
        author_name="Dev",
        author_email="dev@example.com",
        message="init",
        committed_at=now,
    )
    db_session.add(c1)
    db_session.commit()

    dup = Commit(
        repository_id=repo.id,
        branch_name="main",
        sha="1" * 40,
        parent_shas=[],
        author_name="Dev",
        author_email="dev@example.com",
        message="dup",
        committed_at=now,
    )
    db_session.add(dup)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    r1 = AnalysisRun(commit_id=c1.id, status="completed", analyzer_version="builtin@1.0.0", attempt=1)
    r2 = AnalysisRun(commit_id=c1.id, status="completed", analyzer_version="builtin@1.0.0", attempt=2)
    db_session.add_all([r1, r2])
    db_session.commit()
    runs = list(db_session.scalars(select(AnalysisRun).where(AnalysisRun.commit_id == c1.id)))
    assert len(runs) == 2


def test_github_webhook_hmac_and_deduplication(db_session):
    payload = b'{"ref":"refs/heads/main"}'
    import hashlib, hmac

    sig = "sha256=" + hmac.new(b"secret123", payload, hashlib.sha256).hexdigest()
    assert verify_webhook_signature(payload, sig, "secret123") is True
    assert verify_webhook_signature(payload, "sha256=bad", "secret123") is False
    assert verify_webhook_signature(payload, sig, "") is False

    repo = connect_repository(db_session, owner="acme", name="app", provider_repo_id="42", default_branch="main")
    push = {
        "ref": "refs/heads/main",
        "before": "0" * 40,
        "after": "a" * 40,
        "repository": {"id": 42, "owner": {"login": "acme"}, "name": "app"},
        "commits": [
            {
                "id": "a" * 40,
                "message": "add module",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "author": {"name": "Alice", "email": "alice@example.com"},
                "files": [
                    {"path": "mod.py", "status": "added", "additions": 5, "deletions": 0, "content": "def f(x=[]):\n    return x\n"}
                ],
            }
        ],
    }
    res1 = ingest_push_event(db_session, delivery_id="deliv-1", event_type="push", payload=push)
    assert res1["status"] == "processed"
    assert res1["commits_created"] == 1
    assert len(res1["analyses_queued"]) == 1

    res2 = ingest_push_event(db_session, delivery_id="deliv-1", event_type="push", payload=push)
    assert res2["status"] == "duplicate"
    assert res2["commits_created"] == 0


def test_tree_sitter_parsing_python_ts_and_unsupported():
    py_code = (ROOT / "tests" / "fixtures" / "sample_buggy.py").read_text(encoding="utf-8")
    py_res = parse_source(py_code, "python", "sample_buggy.py")
    assert py_res.parse_status == "parsed"
    assert "tree-sitter" in py_res.parser_engine
    assert any(s.name == "process_items" and s.kind == "function" for s in py_res.symbols)
    assert any(s.kind == "import" for s in py_res.symbols)

    ts_code = (ROOT / "tests" / "fixtures" / "sample_buggy.ts").read_text(encoding="utf-8")
    ts_res = parse_source(ts_code, "typescript", "sample_buggy.ts")
    assert ts_res.parse_status == "parsed"
    assert "tree-sitter" in ts_res.parser_engine
    assert any(s.name == "isAdmin" for s in ts_res.symbols)
    assert any(s.name == "User" and s.kind == "interface" for s in ts_res.symbols)

    md_res = parse_source("# hello", "markdown", "README.md")
    assert md_res.parse_status == "unsupported"


def test_junit_parser_and_missing_vs_failed_regression(db_session):
    xml = """<testsuite name="suite">
      <testcase classname="tests.test_a" name="test_ok" time="0.12" />
      <testcase classname="tests.test_a" name="test_bad" time="0.05"><failure message="boom">trace</failure></testcase>
      <testcase classname="tests.test_a" name="test_skip" time="0.0"><skipped message="env"/></testcase>
    </testsuite>"""
    parsed = parse_junit_xml(xml)
    assert len(parsed) == 3
    by_id = {p["stable_test_id"]: p["outcome"] for p in parsed}
    assert by_id["tests.test_a::test_ok"] == "passed"
    assert by_id["tests.test_a::test_bad"] == "failed"
    assert by_id["tests.test_a::test_skip"] == "skipped"

    repo = connect_repository(db_session, owner="acme", name="reg", provider_repo_id="99", default_branch="main")
    now = datetime.now(timezone.utc)
    c1 = Commit(repository_id=repo.id, branch_name="main", sha="1" * 40, parent_shas=[], author_name="A", author_email="", message="base", committed_at=now - timedelta(hours=2))
    c2 = Commit(repository_id=repo.id, branch_name="main", sha="2" * 40, parent_shas=["1" * 40], author_name="A", author_email="", message="curr", committed_at=now - timedelta(hours=1))
    db_session.add_all([c1, c2])
    db_session.commit()

    import_test_run(
        db_session,
        commit=c1,
        provider_run_id="r1",
        environment={"python": "3.13"},
        results=[
            {"stable_test_id": "t::regress", "outcome": "passed"},
            {"stable_test_id": "t::missing_later", "outcome": "passed"},
        ],
    )
    import_test_run(
        db_session,
        commit=c2,
        provider_run_id="r2",
        environment={"python": "3.13"},
        results=[{"stable_test_id": "t::regress", "outcome": "failed", "failure_summary": "AssertionError"}],
    )
    comp = compare_commits(db_session, baseline_commit=c1, current_commit=c2, persist=True)
    assert comp.environment_compatible is True
    assert comp.result_summary["regressions"] == 1
    assert comp.result_summary["missing_tests"] == 1
    trans = {t["stable_test_id"]: t["classification"] for t in comp.result_summary["test_transitions"]}
    assert trans["t::regress"] == "regression"
    assert trans["t::missing_later"] == "missing"

    # Incompatible environments mark comparison uncertain instead of confirmed regression
    c3 = Commit(repository_id=repo.id, branch_name="main", sha="3" * 40, parent_shas=["1" * 40], author_name="A", author_email="", message="env", committed_at=now)
    db_session.add(c3)
    db_session.commit()
    import_test_run(
        db_session,
        commit=c3,
        provider_run_id="r3",
        environment={"python": "3.11"},
        results=[{"stable_test_id": "t::regress", "outcome": "failed"}],
    )
    comp_env = compare_commits(db_session, baseline_commit=c1, current_commit=c3, persist=True)
    assert comp_env.environment_compatible is False
    assert comp_env.result_summary["uncertain"] is True
    assert comp_env.result_summary["regressions"] == 0


def test_ai_service_reference_verification_and_invalid_json_fallback(db_session):
    repo = connect_repository(db_session, owner="acme", name="ai", provider_repo_id="77", default_branch="main")
    now = datetime.now(timezone.utc)
    ingest_push_event(
        db_session,
        delivery_id="ai-deliv-1",
        event_type="push",
        payload={
            "ref": "refs/heads/main",
            "before": "0" * 40,
            "after": "f" * 40,
            "repository": {"id": 77, "owner": {"login": "acme"}, "name": "ai"},
            "commits": [
                {
                    "id": "f" * 40,
                    "message": "buggy commit",
                    "timestamp": now.isoformat(),
                    "author": {"name": "Sam", "email": "sam@example.com"},
                    "files": [
                        {
                            "path": "app.py",
                            "status": "added",
                            "content": (ROOT / "tests" / "fixtures" / "sample_buggy.py").read_text(encoding="utf-8"),
                        }
                    ],
                }
            ],
        },
    )
    run = db_session.scalar(select(AnalysisRun))
    run_analysis_pipeline(db_session, run.id, generate_ai=False)
    findings = list(db_session.scalars(select(Finding).where(Finding.analysis_id == run.id)))
    assert len(findings) >= 3  # mutable default, bare except, eval, == None

    # Valid structured response referencing both real and hallucinated file
    good_provider = FakeLocalProvider(
        parsed={
            "summary": "Mutable default and bare except found.",
            "observations": ["process_items uses mutable default buffer=[]"],
            "hypotheses": ["Shared buffer may leak state across calls"],
            "evidence_references": ["app.py", "nonexistent_hallucinated.py"],
            "suggested_actions": ["Change default to None"],
            "confidence": "medium",
            "uncertainty": "Runtime usage unknown",
            "limitations": ["No tests attached"],
        }
    )
    exp = generate_explanation(db_session, analysis=run, findings=findings, provider=good_provider)
    assert exp.status == "completed"
    refs = {r["label"]: r["verified"] for r in exp.evidence_references}
    assert refs["app.py"] is True
    assert refs["nonexistent_hallucinated.py"] is False

    # Invalid structured output degrades gracefully without deleting findings
    from app.ai.exceptions import InvalidStructuredOutputError

    bad_provider = FakeLocalProvider(error=InvalidStructuredOutputError("Non-JSON response"))
    exp_bad = generate_explanation(db_session, analysis=run, findings=findings, provider=bad_provider)
    assert exp_bad.status == "failed"
    assert len(list(db_session.scalars(select(Finding).where(Finding.analysis_id == run.id)))) >= 3


def test_end_to_end_api_and_mcp_parity(client, db_session):
    # 1. Connect repo
    conn = client.post(
        "/v1/repositories/connect",
        json={"owner": "acme", "name": "demo", "provider_repo_id": "555", "default_branch": "main", "monitored_branches": ["main"]},
    )
    assert conn.status_code == 201
    repo_id = conn.json()["id"]

    # 2. Push commit 1 (clean baseline)
    now = datetime.now(timezone.utc)
    c1_sha = "c" * 40
    c2_sha = "d" * 40
    ev1 = client.post(
        "/v1/events/github",
        headers={"X-GitHub-Event": "push", "X-GitHub-Delivery": "e2e-1"},
        json={
            "ref": "refs/heads/main",
            "before": "0" * 40,
            "after": c1_sha,
            "repository": {"id": 555, "owner": {"login": "acme"}, "name": "demo"},
            "commits": [
                {
                    "id": c1_sha,
                    "message": "baseline calc",
                    "timestamp": (now - timedelta(hours=2)).isoformat(),
                    "author": {"name": "Taylor", "email": "t@acme.example"},
                    "files": [
                        {
                            "path": "calc.py",
                            "status": "added",
                            "content": "def add(a, b):\n    return a + b\n",
                            "patch": "@@ -0,0 +1,2 @@\n+def add(a, b):\n+    return a + b",
                        }
                    ],
                }
            ],
        },
    )
    assert ev1.status_code == 200
    assert ev1.json()["commits_created"] == 1

    # Duplicate event ignored
    ev1_dup = client.post(
        "/v1/events/github",
        headers={"X-GitHub-Event": "push", "X-GitHub-Delivery": "e2e-1"},
        json={"ref": "refs/heads/main", "repository": {"id": 555}, "commits": []},
    )
    assert ev1_dup.json()["status"] == "duplicate"

    # 3. Push commit 2 (buggy + unsupported file)
    ev2 = client.post(
        "/v1/events/github",
        headers={"X-GitHub-Event": "push", "X-GitHub-Delivery": "e2e-2"},
        json={
            "ref": "refs/heads/main",
            "before": c1_sha,
            "after": c2_sha,
            "repository": {"id": 555, "owner": {"login": "acme"}, "name": "demo"},
            "commits": [
                {
                    "id": c2_sha,
                    "parents": [c1_sha],
                    "message": "update calc with dynamic eval",
                    "timestamp": (now - timedelta(hours=1)).isoformat(),
                    "author": {"name": "Taylor", "email": "t@acme.example"},
                    "files": [
                        {
                            "path": "calc.py",
                            "status": "modified",
                            "content": "def add(a, b, memo={}):\n    return eval(f'{a}+{b}')\n",
                            "patch": "@@ -1,2 +1,2 @@\n-def add(a, b):\n-    return a + b\n+def add(a, b, memo={}):\n+    return eval(f'{a}+{b}')",
                        },
                        {
                            "path": "docs/notes.md",
                            "status": "added",
                            "content": "# Notes",
                        },
                    ],
                }
            ],
        },
    )
    assert ev2.status_code == 200

    # List commits
    commits_resp = client.get(f"/v1/repositories/{repo_id}/commits")
    assert commits_resp.status_code == 200
    assert commits_resp.json()["total"] == 2
    items = commits_resp.json()["items"]
    c2_id = next(i["id"] for i in items if i["sha"] == c2_sha)
    c1_id = next(i["id"] for i in items if i["sha"] == c1_sha)

    # Import CI test runs -> regression!
    client.post(
        f"/v1/commits/{c1_id}/tests",
        json={
            "provider_run_id": "ci-1",
            "environment": {"python": "3.13"},
            "results": [{"stable_test_id": "test_calc::test_add", "outcome": "passed"}],
        },
    )
    client.post(
        f"/v1/commits/{c2_id}/tests",
        json={
            "provider_run_id": "ci-2",
            "environment": {"python": "3.13"},
            "results": [{"stable_test_id": "test_calc::test_add", "outcome": "failed", "failure_summary": "TypeError"}],
        },
    )

    # Verify comparison & regression
    comp_resp = client.get(f"/v1/comparisons?baseline_commit_id={c1_id}&current_commit_id={c2_id}")
    assert comp_resp.status_code == 200
    comp = comp_resp.json()
    assert comp["result_summary"]["regressions"] == 1
    assert len(comp["origin_candidates"]) >= 1

    # Verify findings & review workflow
    findings_resp = client.get(f"/v1/repositories/{repo_id}/findings")
    assert findings_resp.status_code == 200
    findings = findings_resp.json()["items"]
    assert len(findings) >= 2
    fid = findings[0]["id"]

    rev = client.patch(f"/v1/findings/{fid}/review", json={"disposition": "confirmed", "note": "Verified bug"})
    assert rev.status_code == 200
    assert rev.json()["review_status"] == "confirmed"

    # Manual reanalysis preserves previous run history without duplicating findings in API/MCP
    findings_before_reanalysis = len(client.get(f"/v1/repositories/{repo_id}/findings").json()["items"])
    re_resp = client.post(f"/v1/commits/{c2_id}/analyses", json={"force": True})
    assert re_resp.status_code == 202
    detail = client.get(f"/v1/commits/{c2_id}").json()
    assert len(detail["analyses"]) == 2
    assert len(client.get(f"/v1/repositories/{repo_id}/findings").json()["items"]) == findings_before_reanalysis

    # Explanation endpoint works deterministically when local Ollama runtime is offline
    exp = client.get(f"/v1/findings/{fid}/explanation")
    assert exp.status_code == 200
    assert exp.json()["status"] in {"unavailable", "failed"}
    assert len(exp.json()["evidence_references"]) >= 1

    # Report endpoint
    rep = client.get(f"/v1/repositories/{repo_id}/reports?contributor=Taylor")
    assert rep.status_code == 200
    assert rep.json()["total_commits"] == 2
    assert len(rep.json()["suggestions"]) >= 1

    # MCP server tool parity + discovery
    server = create_mcp_server()
    assert server is not None
    auth_all = AuthContext(subject="test", allow_all=True)
    mcp_repos = list_repositories_tool(db_session, auth_all)
    assert len(mcp_repos["repositories"]) == 1
    mcp_commit = get_commit_summary_tool(db_session, auth_all, c2_id)
    assert mcp_commit["commit"]["sha"] == c2_sha
    mcp_findings = list_findings_tool(db_session, auth_all, repo_id)
    assert mcp_findings["count"] == len(client.get(f"/v1/repositories/{repo_id}/findings").json()["items"])
    mcp_comp = compare_commits_tool(db_session, auth_all, c1_id, c2_id)
    assert mcp_comp["summary"]["regressions"] == 1
    mcp_regs = get_regressions_tool(db_session, auth_all, repo_id)
    assert len(mcp_regs["regressions"]) == 1
    mcp_origins = get_origin_candidates_tool(db_session, auth_all, comparison_id=comp["id"])
    assert len(mcp_origins["candidates"]) >= 1
    mcp_exp = get_finding_explanation_tool(db_session, auth_all, fid)
    assert mcp_exp["status"] in {"unavailable", "failed"}
    mcp_rep = get_repository_report_tool(db_session, auth_all, repo_id)
    assert mcp_rep["report"]["total_commits"] == 2

    # Access restriction enforced in MCP identically to API
    auth_denied = AuthContext(subject="restricted", allow_all=False, allowed_repository_ids={"other-repo"})
    with pytest.raises(ForbiddenError):
        list_findings_tool(db_session, auth_denied, repo_id)

    # Disconnect stops future push processing
    disc = client.delete(f"/v1/repositories/{repo_id}")
    assert disc.status_code == 200
    assert disc.json()["connection_status"] == "disconnected"
    ev3 = client.post(
        "/v1/events/github",
        headers={"X-GitHub-Event": "push", "X-GitHub-Delivery": "e2e-3"},
        json={"ref": "refs/heads/main", "repository": {"id": 555}, "commits": [{"id": "e" * 40, "message": "ignored"}]},
    )
    assert ev3.json()["status"] == "ignored"


def test_must_fix_security_and_consistency_guards(client, db_session, monkeypatch):
    import io
    import zipfile
    from types import SimpleNamespace
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.main import create_app
    from app.models import FileRevision
    from app.services import analyzer as analyzer_mod
    from app.services import github as github_mod

    # 1. SemgrepAdapter refuses path traversal and absolute paths
    adapter = analyzer_mod.SemgrepAdapter()
    adapter._binary = "fake-semgrep"
    written: list[Path] = []

    def fake_run(cmd, **_kwargs):
        tmpdir = Path(cmd[-1])
        written.extend(p for p in tmpdir.rglob("*") if p.is_file())
        return SimpleNamespace(returncode=0, stdout='{"results": []}', stderr="")

    monkeypatch.setattr(analyzer_mod.subprocess, "run", fake_run)
    bad_files = [
        FileRevision(path="../../escape.py", language="python", content="x = 1\n", content_hash="1"),
        FileRevision(path="/tmp/abs_escape.py", language="python", content="x = 2\n", content_hash="2"),
        FileRevision(path="safe/mod.py", language="python", content="x = 3\n", content_hash="3"),
    ]
    adapter.analyze_files(bad_files)
    assert [p.name for p in written] == ["mod.py"]

    # 2. Wildcard CORS never enables credentials
    monkeypatch.setenv("CORS_ORIGINS", "")
    get_settings.cache_clear()
    try:
        cors_app = create_app()
        cors_resp = TestClient(cors_app).get("/health", headers={"Origin": "https://evil.example"})
        assert cors_resp.headers.get("access-control-allow-credentials") != "true"
    finally:
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
        get_settings.cache_clear()

    # 3. Production webhook without secret fails closed; /v1/ai/status & /connect enforce auth
    scope = AccessScope(
        name="scoped-token",
        token_hash=hash_token("scoped-secret"),
        allow_all=False,
        allowed_repository_ids=[],
        is_active=True,
    )
    db_session.add(scope)
    db_session.commit()

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "")
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    get_settings.cache_clear()
    try:
        wh = client.post(
            "/v1/events/github",
            headers={"X-GitHub-Event": "push", "X-GitHub-Delivery": "prod-1"},
            json={"ref": "refs/heads/main", "repository": {"id": 1}, "commits": []},
        )
        assert wh.status_code == 401
        assert client.get("/v1/ai/status").status_code == 401
        assert (
            client.post(
                "/v1/repositories/connect",
                headers={"Authorization": "Bearer scoped-secret"},
                json={"owner": "acme", "name": "blocked"},
            ).status_code
            == 403
        )
    finally:
        monkeypatch.delenv("APP_ENV", raising=False)
        monkeypatch.delenv("GITHUB_WEBHOOK_SECRET", raising=False)
        monkeypatch.delenv("AUTH_REQUIRED", raising=False)
        get_settings.cache_clear()

    # 4. JUnit upload triggers regression detection & empty report filter returns 0 regressions
    repo = connect_repository(db_session, owner="acme", name="junit-co", provider_repo_id="808", default_branch="main")
    now = datetime.now(timezone.utc)
    c1 = Commit(repository_id=repo.id, branch_name="main", sha="1" * 40, parent_shas=[], author_name="A", author_email="", message="base", committed_at=now - timedelta(hours=1))
    c2 = Commit(repository_id=repo.id, branch_name="main", sha="2" * 40, parent_shas=["1" * 40], author_name="A", author_email="", message="curr", committed_at=now)
    db_session.add_all([c1, c2])
    db_session.commit()

    pass_xml = '<testsuite><testcase classname="t" name="case1" time="0.01"/></testsuite>'
    fail_xml = '<testsuite><testcase classname="t" name="case1" time="0.01"><failure message="boom"/></testcase></testsuite>'
    assert client.post(f"/v1/commits/{c1.id}/tests/junit?provider_run_id=j1", content=pass_xml).status_code == 201
    assert client.post(f"/v1/commits/{c2.id}/tests/junit?provider_run_id=j2", content=fail_xml).status_code == 201

    regs = client.get(f"/v1/repositories/{repo.id}/regressions").json()
    assert len(regs) == 1
    assert regs[0]["result_summary"]["regressions"] == 1

    empty_rep = client.get(f"/v1/repositories/{repo.id}/reports?contributor=NobodyHere").json()
    assert empty_rep["total_commits"] == 0
    assert empty_rep["regression_history"] == []

    # 5. ZIP total uncompressed budget stops multi-entry expansion
    monkeypatch.setattr(github_mod, "_MAX_ARTIFACT_TOTAL_BYTES", 500)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx in range(5):
            zf.writestr(f"r{idx}.json", json.dumps({"results": [{"stable_test_id": f"t::x{idx}", "outcome": "passed", "failure_summary": "a" * 200}]}))
    parsed_zip = github_mod._parse_test_results_from_zip(buf.getvalue())
    assert len(parsed_zip) < 5
