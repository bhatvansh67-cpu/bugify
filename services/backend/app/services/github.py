from __future__ import annotations

import hashlib
import hmac
import io
import json
import logging
import zipfile
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.errors import ExternalServiceError
from app.models import AnalysisRun, Branch, Commit, EventDelivery, FileRevision, Repository

logger = logging.getLogger(__name__)


@dataclass
class GitHubRepoMetadata:
    provider_repo_id: str
    owner: str
    name: str
    default_branch: str
    branches: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class GitHubCommitDetail:
    sha: str
    parent_shas: list[str]
    author_name: str
    author_email: str
    message: str
    committed_at: datetime
    files: list[dict[str, Any]] = field(default_factory=list)


class GitHubAdapter(ABC):
    @abstractmethod
    def get_repository(self, owner: str, name: str) -> GitHubRepoMetadata: ...

    @abstractmethod
    def list_branches(self, owner: str, name: str) -> list[dict[str, Any]]: ...

    @abstractmethod
    def get_commit(self, owner: str, name: str, sha: str) -> GitHubCommitDetail: ...

    @abstractmethod
    def get_file_content(self, owner: str, name: str, path: str, ref: str) -> str | None: ...

    @abstractmethod
    def list_workflow_runs(self, owner: str, name: str, head_sha: str) -> list[dict[str, Any]]: ...

    @abstractmethod
    def list_run_artifacts(self, owner: str, name: str, run_id: int | str) -> list[dict[str, Any]]: ...

    @abstractmethod
    def download_artifact_zip(self, owner: str, name: str, artifact_id: int | str) -> bytes | None: ...


class HttpxGitHubAdapter(GitHubAdapter):
    """Real GitHub REST API adapter using httpx."""

    def __init__(self, token: str | None = None, base_url: str | None = None) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.github_api_base_url).rstrip("/")
        self.token = token if token is not None else settings.github_token

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.get(url, headers=self._headers(), params=params)
        except httpx.HTTPError as exc:
            raise ExternalServiceError("github", f"GitHub API request failed: {exc}") from exc
        if resp.status_code >= 400:
            raise ExternalServiceError(
                "github",
                f"GitHub API returned {resp.status_code} for {path}: {resp.text[:300]}",
                status_code=502 if resp.status_code >= 500 else resp.status_code,
            )
        return resp.json()

    def get_repository(self, owner: str, name: str) -> GitHubRepoMetadata:
        data = self._get(f"/repos/{owner}/{name}")
        branches = self.list_branches(owner, name)
        return GitHubRepoMetadata(
            provider_repo_id=str(data["id"]),
            owner=data["owner"]["login"],
            name=data["name"],
            default_branch=data.get("default_branch", "main"),
            branches=branches,
        )

    def list_branches(self, owner: str, name: str) -> list[dict[str, Any]]:
        data = self._get(f"/repos/{owner}/{name}/branches", params={"per_page": 100})
        return [
            {"name": b["name"], "head_sha": (b.get("commit") or {}).get("sha")}
            for b in data
        ]

    def get_commit(self, owner: str, name: str, sha: str) -> GitHubCommitDetail:
        data = self._get(f"/repos/{owner}/{name}/commits/{sha}")
        commit_info = data.get("commit", {})
        author = commit_info.get("author") or {}
        ts_raw = author.get("date")
        committed_at = (
            datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
            if ts_raw
            else datetime.now(timezone.utc)
        )
        files = []
        for f in data.get("files", []):
            status = f.get("status", "modified")
            if status not in {"added", "modified", "renamed", "removed", "deleted"}:
                status = "modified"
            if status == "removed":
                status = "deleted"
            files.append(
                {
                    "path": f["filename"],
                    "status": status,
                    "previous_path": f.get("previous_filename"),
                    "additions": int(f.get("additions", 0)),
                    "deletions": int(f.get("deletions", 0)),
                    "patch": f.get("patch"),
                }
            )
        return GitHubCommitDetail(
            sha=data["sha"],
            parent_shas=[p["sha"] for p in data.get("parents", [])],
            author_name=author.get("name", "unknown"),
            author_email=author.get("email", ""),
            message=commit_info.get("message", ""),
            committed_at=committed_at,
            files=files,
        )

    def get_file_content(self, owner: str, name: str, path: str, ref: str) -> str | None:
        url = f"{self.base_url}/repos/{owner}/{name}/contents/{path}"
        headers = {**self._headers(), "Accept": "application/vnd.github.raw+json"}
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.get(url, headers=headers, params={"ref": ref})
        except httpx.HTTPError:
            return None
        if resp.status_code != 200:
            return None
        return resp.text

    def list_workflow_runs(self, owner: str, name: str, head_sha: str) -> list[dict[str, Any]]:
        data = self._get(
            f"/repos/{owner}/{name}/actions/runs",
            params={"head_sha": head_sha, "per_page": 20},
        )
        return list(data.get("workflow_runs") or [])

    def list_run_artifacts(self, owner: str, name: str, run_id: int | str) -> list[dict[str, Any]]:
        data = self._get(
            f"/repos/{owner}/{name}/actions/runs/{run_id}/artifacts",
            params={"per_page": 50},
        )
        return list(data.get("artifacts") or [])

    def download_artifact_zip(self, owner: str, name: str, artifact_id: int | str) -> bytes | None:
        url = f"{self.base_url}/repos/{owner}/{name}/actions/artifacts/{artifact_id}/zip"
        try:
            with httpx.Client(timeout=30.0, follow_redirects=True) as client:
                resp = client.get(url, headers=self._headers())
        except httpx.HTTPError:
            return None
        if resp.status_code != 200:
            return None
        return resp.content


def verify_webhook_signature(payload_body: bytes, signature_header: str | None, secret: str) -> bool:
    """Verify GitHub X-Hub-Signature-256 HMAC signature."""
    if not secret:
        return False
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), payload_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def content_hash(text: str | None) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def normalize_file_status(raw_status: str) -> str:
    if raw_status == "removed":
        return "deleted"
    if raw_status in {"added", "modified", "renamed", "deleted"}:
        return raw_status
    return "modified"


def connect_repository(
    db: Session,
    *,
    owner: str,
    name: str,
    provider_repo_id: str | None = None,
    installation_id: str | None = None,
    default_branch: str = "main",
    monitored_branches: list[str] | None = None,
    sync_from_github: bool = False,
    adapter: GitHubAdapter | None = None,
) -> Repository:
    branches_data: list[dict[str, Any]] = []
    if sync_from_github:
        client = adapter or HttpxGitHubAdapter()
        meta = client.get_repository(owner, name)
        provider_repo_id = meta.provider_repo_id
        owner = meta.owner
        name = meta.name
        default_branch = meta.default_branch
        branches_data = meta.branches

    repo_key = provider_repo_id or f"{owner}/{name}".lower()
    repo = db.scalar(
        select(Repository).where(
            Repository.provider == "github",
            Repository.provider_repo_id == repo_key,
        )
    )
    now = datetime.now(timezone.utc)
    if repo is None:
        repo = Repository(
            provider="github",
            provider_repo_id=repo_key,
            installation_id=installation_id,
            owner=owner,
            name=name,
            default_branch=default_branch,
            monitoring_enabled=True,
            connection_status="connected",
            last_synced_at=now if sync_from_github else None,
            analysis_config={"languages": ["python", "javascript", "typescript"], "ai_enabled": True},
        )
        db.add(repo)
        db.flush()
    else:
        repo.owner = owner
        repo.name = name
        repo.default_branch = default_branch
        repo.installation_id = installation_id or repo.installation_id
        repo.connection_status = "connected"
        repo.monitoring_enabled = True
        repo.last_error = None
        if sync_from_github:
            repo.last_synced_at = now

    if not branches_data:
        seed_names = monitored_branches or [default_branch]
        if default_branch not in seed_names:
            seed_names = [default_branch, *seed_names]
        branches_data = [{"name": b, "head_sha": None} for b in seed_names]

    selected = set(monitored_branches) if monitored_branches is not None else {default_branch}
    existing = {b.name: b for b in repo.branches}
    for b in branches_data:
        bname = b["name"]
        if bname in existing:
            existing[bname].head_sha = b.get("head_sha") or existing[bname].head_sha
            existing[bname].is_default = bname == default_branch
            if monitored_branches is not None:
                existing[bname].monitoring_enabled = bname in selected
        else:
            db.add(
                Branch(
                    repository_id=repo.id,
                    name=bname,
                    head_sha=b.get("head_sha"),
                    is_default=bname == default_branch,
                    monitoring_enabled=bname in selected,
                )
            )
    db.commit()
    db.refresh(repo)
    return repo


def disconnect_repository(db: Session, repo: Repository) -> Repository:
    repo.monitoring_enabled = False
    repo.connection_status = "disconnected"
    for branch in repo.branches:
        branch.monitoring_enabled = False
    db.commit()
    db.refresh(repo)
    return repo


def ingest_push_event(
    db: Session,
    *,
    delivery_id: str,
    event_type: str,
    payload: dict[str, Any],
    adapter: GitHubAdapter | None = None,
    enqueue_fn=None,
) -> dict[str, Any]:
    """Ingest a GitHub push event idempotently using provider_delivery_id."""
    existing_delivery = db.scalar(
        select(EventDelivery).where(
            EventDelivery.provider == "github",
            EventDelivery.provider_delivery_id == delivery_id,
        )
    )
    if existing_delivery is not None:
        logger.info(
            "Duplicate GitHub delivery ignored",
            extra={"delivery_id": delivery_id, "event": event_type, "repository_id": existing_delivery.repository_id},
        )
        return {
            "delivery_id": delivery_id,
            "status": "duplicate",
            "event_delivery_id": existing_delivery.id,
            "commits_created": 0,
            "analyses_queued": [],
        }

    delivery = EventDelivery(
        provider="github",
        provider_delivery_id=delivery_id,
        event_type=event_type,
        processing_status="processing",
    )
    db.add(delivery)
    db.flush()

    try:
        repo_payload = payload.get("repository") or {}
        provider_repo_id = str(repo_payload.get("id") or "")
        owner = (repo_payload.get("owner") or {}).get("login") or (repo_payload.get("owner") or {}).get("name") or ""
        name = repo_payload.get("name") or ""
        if not provider_repo_id and owner and name:
            provider_repo_id = f"{owner}/{name}".lower()

        repo = db.scalar(
            select(Repository).where(
                Repository.provider == "github",
                Repository.provider_repo_id == provider_repo_id,
            )
        )
        if repo is None and owner and name:
            repo = db.scalar(
                select(Repository).where(
                    Repository.owner == owner,
                    Repository.name == name,
                )
            )
        if repo is None:
            delivery.processing_status = "ignored"
            delivery.error_message = f"Repository '{owner}/{name}' is not connected."
            delivery.processed_at = datetime.now(timezone.utc)
            db.commit()
            return {
                "delivery_id": delivery_id,
                "status": "ignored",
                "reason": delivery.error_message,
                "commits_created": 0,
                "analyses_queued": [],
            }

        delivery.repository_id = repo.id
        if not repo.monitoring_enabled or repo.connection_status != "connected":
            delivery.processing_status = "ignored"
            delivery.error_message = "Repository monitoring is disabled or disconnected."
            delivery.processed_at = datetime.now(timezone.utc)
            db.commit()
            return {
                "delivery_id": delivery_id,
                "status": "ignored",
                "reason": delivery.error_message,
                "commits_created": 0,
                "analyses_queued": [],
            }

        if event_type != "push":
            delivery.processing_status = "processed"
            delivery.processed_at = datetime.now(timezone.utc)
            db.commit()
            return {"delivery_id": delivery_id, "status": "processed", "commits_created": 0, "analyses_queued": []}

        ref = payload.get("ref", "")
        branch_name = ref.removeprefix("refs/heads/") if ref.startswith("refs/heads/") else ref
        branch = db.scalar(
            select(Branch).where(Branch.repository_id == repo.id, Branch.name == branch_name)
        )
        if branch is None:
            branch = Branch(
                repository_id=repo.id,
                name=branch_name,
                head_sha=payload.get("after"),
                is_default=(branch_name == repo.default_branch),
                monitoring_enabled=(branch_name == repo.default_branch),
            )
            db.add(branch)
            db.flush()
        else:
            branch.head_sha = payload.get("after") or branch.head_sha

        if not branch.monitoring_enabled:
            delivery.processing_status = "ignored"
            delivery.error_message = f"Branch '{branch_name}' is not monitored."
            delivery.processed_at = datetime.now(timezone.utc)
            db.commit()
            return {
                "delivery_id": delivery_id,
                "status": "ignored",
                "reason": delivery.error_message,
                "commits_created": 0,
                "analyses_queued": [],
            }

        raw_commits = payload.get("commits") or []
        created_commits: list[Commit] = []
        queued_analysis_ids: list[str] = []

        for raw in raw_commits:
            sha = raw.get("id") or raw.get("sha")
            if not sha:
                continue
            existing_commit = db.scalar(
                select(Commit).where(Commit.repository_id == repo.id, Commit.sha == sha)
            )
            if existing_commit is not None:
                continue

            # Build changed files from webhook payload (or fetch enriched detail from adapter)
            changed_files: list[dict[str, Any]] = []
            if "files" in raw and isinstance(raw["files"], list):
                for f in raw["files"]:
                    changed_files.append(
                        {
                            "path": f["path"],
                            "status": normalize_file_status(f.get("status", "modified")),
                            "previous_path": f.get("previous_path"),
                            "additions": int(f.get("additions", 0)),
                            "deletions": int(f.get("deletions", 0)),
                            "patch": f.get("patch"),
                            "content": f.get("content"),
                        }
                    )
            else:
                for p in raw.get("added", []):
                    changed_files.append({"path": p, "status": "added", "additions": 0, "deletions": 0})
                for p in raw.get("modified", []):
                    changed_files.append({"path": p, "status": "modified", "additions": 0, "deletions": 0})
                for p in raw.get("removed", []):
                    changed_files.append({"path": p, "status": "deleted", "additions": 0, "deletions": 0})
                if adapter is not None:
                    try:
                        detail = adapter.get_commit(repo.owner, repo.name, sha)
                        if detail.files:
                            changed_files = detail.files
                    except Exception as exc:
                        logger.warning(
                            "Could not enrich commit files from GitHub adapter",
                            extra={"repository_id": repo.id, "commit_sha": sha, "event": str(exc)},
                        )

            ts_raw = raw.get("timestamp")
            committed_at = (
                datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
                if ts_raw
                else datetime.now(timezone.utc)
            )
            author = raw.get("author") or {}
            parent_shas = raw.get("parents") or (
                [payload["before"]] if payload.get("before") and not set(payload["before"]) == {"0"} else []
            )

            commit = Commit(
                repository_id=repo.id,
                branch_name=branch_name,
                sha=sha,
                parent_shas=parent_shas,
                author_name=author.get("name", "unknown"),
                author_email=author.get("email", ""),
                message=raw.get("message", ""),
                changed_files=[
                    {k: v for k, v in f.items() if k != "content"} for f in changed_files
                ],
                committed_at=committed_at,
            )
            db.add(commit)
            db.flush()

            # Create initial FileRevision rows for every changed file
            for f in changed_files:
                file_content = f.get("content")
                if file_content is None and adapter is not None and f["status"] != "deleted":
                    try:
                        file_content = adapter.get_file_content(repo.owner, repo.name, f["path"], sha)
                    except Exception:
                        file_content = None
                db.add(
                    FileRevision(
                        commit_id=commit.id,
                        path=f["path"],
                        change_status=f["status"],
                        previous_path=f.get("previous_path"),
                        language=detect_language(f["path"]),
                        content_hash=content_hash(file_content if file_content is not None else f.get("patch")),
                        content=file_content,
                        patch=f.get("patch"),
                        additions=int(f.get("additions", 0)),
                        deletions=int(f.get("deletions", 0)),
                        parse_status="pending" if f["status"] != "deleted" else "unsupported",
                    )
                )

            baseline_id = None
            if parent_shas:
                parent_commit = db.scalar(
                    select(Commit).where(Commit.repository_id == repo.id, Commit.sha == parent_shas[0])
                )
                if parent_commit:
                    baseline_id = parent_commit.id

            analysis = AnalysisRun(
                commit_id=commit.id,
                baseline_commit_id=baseline_id,
                status="queued",
                analyzer_version="pending",
                attempt=1,
                idempotency_key=f"{commit.id}:push:{delivery_id}",
                stage="queued",
            )
            db.add(analysis)
            db.flush()
            created_commits.append(commit)
            queued_analysis_ids.append(analysis.id)

        repo.last_synced_at = datetime.now(timezone.utc)
        repo.last_error = None
        delivery.processing_status = "processed"
        delivery.processed_at = datetime.now(timezone.utc)
        db.commit()

        if enqueue_fn is not None:
            for analysis_id in queued_analysis_ids:
                enqueue_fn(analysis_id)

        logger.info(
            "Processed GitHub push event",
            extra={
                "repository_id": repo.id,
                "delivery_id": delivery_id,
                "event": "push",
                "job_status": "queued",
            },
        )
        return {
            "delivery_id": delivery_id,
            "status": "processed",
            "repository_id": repo.id,
            "commits_created": len(created_commits),
            "analyses_queued": queued_analysis_ids,
        }
    except Exception as exc:
        delivery.processing_status = "failed"
        delivery.error_message = str(exc)
        delivery.processed_at = datetime.now(timezone.utc)
        db.commit()
        logger.error(
            "Failed processing GitHub push event",
            extra={"delivery_id": delivery_id, "event": event_type},
            exc_info=True,
        )
        raise


def detect_language(path: str) -> str:
    lower = path.lower()
    if lower.endswith(".py"):
        return "python"
    if lower.endswith((".ts", ".tsx", ".mts", ".cts")):
        return "typescript"
    if lower.endswith((".js", ".jsx", ".mjs", ".cjs")):
        return "javascript"
    if lower.endswith(".json"):
        return "json"
    if lower.endswith((".yml", ".yaml")):
        return "yaml"
    if lower.endswith(".md"):
        return "markdown"
    if lower.endswith(".sql"):
        return "sql"
    return "unsupported"


_MAX_ARTIFACT_ENTRY_BYTES = 10 * 1024 * 1024  # 10 MB per file guard against zip bombs
_MAX_ARTIFACT_TOTAL_BYTES = 50 * 1024 * 1024  # 50 MB total uncompressed guard across all entries


def _read_zip_entry_bounded(zf: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes | None:
    if limit <= 0:
        return None
    with zf.open(info) as fp:
        data = fp.read(limit + 1)
    if len(data) > limit:
        return None
    return data


def _parse_test_results_from_zip(zip_bytes: bytes) -> list[dict[str, Any]]:
    """Safely extract JUnit XML and normalized JSON test result entries from an artifact ZIP."""
    from app.services.regression import parse_junit_xml

    parsed: list[dict[str, Any]] = []
    remaining = _MAX_ARTIFACT_TOTAL_BYTES
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for info in zf.infolist():
            if remaining <= 0:
                break
            if info.is_dir() or info.file_size > _MAX_ARTIFACT_ENTRY_BYTES:
                continue
            name = info.filename.lower()
            if not (name.endswith(".xml") or name.endswith(".json")):
                continue
            entry_limit = min(_MAX_ARTIFACT_ENTRY_BYTES, remaining)
            raw = _read_zip_entry_bounded(zf, info, entry_limit)
            if raw is None:
                continue
            remaining -= len(raw)
            text = raw.decode("utf-8", errors="replace")
            if name.endswith(".xml"):
                try:
                    parsed.extend(parse_junit_xml(text))
                except Exception:
                    continue
            else:
                try:
                    data = json.loads(text)
                    items = data.get("results") if isinstance(data, dict) else data
                    if isinstance(items, list):
                        for item in items:
                            if (
                                isinstance(item, dict)
                                and item.get("stable_test_id")
                                and item.get("outcome") in {"passed", "failed", "skipped", "flaky"}
                            ):
                                parsed.append(
                                    {
                                        "stable_test_id": str(item["stable_test_id"]),
                                        "outcome": str(item["outcome"]),
                                        "duration_ms": item.get("duration_ms"),
                                        "failure_summary": item.get("failure_summary"),
                                    }
                                )
                except Exception:
                    continue
    return parsed


def sync_github_actions_test_runs(
    db: Session,
    commit: Commit,
    *,
    adapter: GitHubAdapter | None = None,
) -> dict[str, Any]:
    """Poll GitHub Actions workflow runs and test-report artifacts for a commit."""
    from app.services.origin_tracker import compute_origin_candidates_for_comparison
    from app.services.regression import compare_commits, import_test_run, select_baseline_commit

    repo = commit.repository
    client = adapter or HttpxGitHubAdapter()
    runs = client.list_workflow_runs(repo.owner, repo.name, commit.sha)

    imported_runs: list[str] = []
    skipped_runs: list[str] = []
    errors: list[str] = []

    for wf in runs:
        run_id = wf.get("id")
        if run_id is None:
            continue
        status = str(wf.get("status") or "").lower()
        if status and status != "completed":
            skipped_runs.append(str(run_id))
            continue

        attempt = int(wf.get("run_attempt") or 1)
        provider_run_id = f"gh-actions-{run_id}"
        environment = {
            "provider": "github-actions",
            "workflow": str(wf.get("name") or "ci"),
        }
        if wf.get("head_branch"):
            environment["branch"] = str(wf["head_branch"])

        collected_results: list[dict[str, Any]] = []
        try:
            artifacts = client.list_run_artifacts(repo.owner, repo.name, run_id)
            for art in artifacts:
                if art.get("expired"):
                    continue
                art_name = str(art.get("name") or "").lower()
                if not any(tok in art_name for tok in ("junit", "test", "report", "pytest", "results")):
                    continue
                art_id = art.get("id")
                if art_id is None:
                    continue
                zip_bytes = client.download_artifact_zip(repo.owner, repo.name, art_id)
                if zip_bytes:
                    collected_results.extend(_parse_test_results_from_zip(zip_bytes))
        except Exception as exc:
            errors.append(f"Run {run_id}: {exc}")

        # Deduplicate results within the same workflow run keeping latest entry
        dedup: dict[str, dict[str, Any]] = {}
        for r in collected_results:
            dedup[r["stable_test_id"]] = r

        ts_raw = wf.get("updated_at") or wf.get("created_at")
        recorded_at = (
            datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
            if isinstance(ts_raw, str) and ts_raw
            else datetime.now(timezone.utc)
        )

        tr = import_test_run(
            db,
            commit=commit,
            provider_run_id=provider_run_id,
            attempt=attempt,
            environment=environment,
            results=list(dedup.values()),
            recorded_at=recorded_at,
        )
        imported_runs.append(tr.id)

    if imported_runs:
        baseline = select_baseline_commit(db, commit)
        if baseline is not None:
            comp = compare_commits(db, baseline_commit=baseline, current_commit=commit, persist=True)
            compute_origin_candidates_for_comparison(db, comp)

    logger.info(
        "Synced GitHub Actions test runs",
        extra={
            "repository_id": repo.id,
            "commit_id": commit.id,
            "commit_sha": commit.sha,
            "event": "github_actions_sync",
        },
    )
    return {
        "commit_id": commit.id,
        "commit_sha": commit.sha,
        "workflow_runs_found": len(runs),
        "test_runs_imported": len(imported_runs),
        "test_run_ids": imported_runs,
        "skipped_incomplete_runs": skipped_runs,
        "errors": errors,
    }
