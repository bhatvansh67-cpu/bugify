from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

_BACKEND_DIR = str(Path(__file__).resolve().parents[2] / "backend")
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from mcp.server import MCPServer

from app.auth import resolve_auth_context
from app.database import get_session_factory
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


def create_mcp_server() -> MCPServer:
    server = MCPServer(
        name="bugify-repository-intelligence",
        title="Bugify Repository Intelligence MCP",
        description="Read-oriented MCP server exposing repository commits, findings, regressions, origins, explanations, and reports.",
        version="1.0.0",
    )

    def _with_db(fn, *args, **kwargs) -> dict[str, Any]:
        session_factory = get_session_factory()
        db = session_factory()
        try:
            token = os.getenv("MCP_API_KEY") or None
            auth = resolve_auth_context(db, token)
            return fn(db, auth, *args, **kwargs)
        finally:
            db.close()

    @server.tool(name="list_repositories", description="List authorized repositories connected to Bugify.")
    def list_repositories() -> dict[str, Any]:
        return _with_db(list_repositories_tool)

    @server.tool(name="get_commit_summary", description="Get commit metadata, analysis status, and changed files.")
    def get_commit_summary(commit_id: str) -> dict[str, Any]:
        return _with_db(get_commit_summary_tool, commit_id=commit_id)

    @server.tool(name="list_findings", description="List static quality and functional findings for a repository.")
    def list_findings(
        repository_id: str,
        category: str | None = None,
        review_status: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        return _with_db(list_findings_tool, repository_id=repository_id, category=category, review_status=review_status, limit=limit)

    @server.tool(name="compare_commits", description="Compare findings and test outcomes between two commits.")
    def compare_commits(baseline_commit_id: str, current_commit_id: str) -> dict[str, Any]:
        return _with_db(compare_commits_tool, baseline_commit_id=baseline_commit_id, current_commit_id=current_commit_id)

    @server.tool(name="get_regressions", description="Retrieve detected test regressions and uncertain comparisons for a repository.")
    def get_regressions(repository_id: str) -> dict[str, Any]:
        return _with_db(get_regressions_tool, repository_id=repository_id)

    @server.tool(name="get_origin_candidates", description="Retrieve ranked candidate introducing commits for a finding or comparison.")
    def get_origin_candidates(finding_id: str | None = None, comparison_id: str | None = None) -> dict[str, Any]:
        return _with_db(get_origin_candidates_tool, finding_id=finding_id, comparison_id=comparison_id)

    @server.tool(name="get_finding_explanation", description="Retrieve an evidence-grounded explanation for a specific finding.")
    def get_finding_explanation(finding_id: str) -> dict[str, Any]:
        return _with_db(get_finding_explanation_tool, finding_id=finding_id)

    @server.tool(name="get_repository_report", description="Generate a filtered repository quality and regression report.")
    def get_repository_report(
        repository_id: str,
        branch: str | None = None,
        contributor: str | None = None,
    ) -> dict[str, Any]:
        return _with_db(get_repository_report_tool, repository_id=repository_id, branch=branch, contributor=contributor)

    return server


def main() -> None:
    server = create_mcp_server()
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
