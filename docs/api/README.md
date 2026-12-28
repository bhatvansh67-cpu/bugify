# API Reference (v1)

Base URL (local): `http://localhost:8000`  
Interactive OpenAPI docs: `http://localhost:8000/docs`

## Authentication

When `AUTH_REQUIRED=true`, supply either:
- `Authorization: Bearer <token>`
- `X-API-Key: <token>`

Errors follow a consistent envelope:
```json
{
  "error": {
    "code": "not_found",
    "message": "Repository '...' was not found.",
    "details": null
  }
}
```

## Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Service and database health check |
| `GET` | `/v1/ai/status` | Local LLM runtime health, configured model, installed models, last inference status |
| `GET` | `/v1/repositories` | Paginated list of authorized repositories |
| `POST` | `/v1/repositories/connect` | Connect a GitHub repository (optional `sync_from_github`) |
| `GET` | `/v1/repositories/{id}` | Repository details, branches, open findings count |
| `PATCH` | `/v1/repositories/{id}` | Update monitoring, default branch, or `analysis_config` |
| `DELETE` | `/v1/repositories/{id}` | Disconnect repository and stop future ingestion |
| `GET` | `/v1/repositories/{id}/commits` | Searchable, branch-filtered, paginated commits |
| `GET` | `/v1/commits/{id}` | Full commit detail (diffs, symbols, findings, tests, explanation) |
| `POST` | `/v1/commits/{id}/analyses` | Queue analysis or manual reanalysis (HTTP 202) |
| `GET` | `/v1/analyses/{id}` | Durable analysis job status |
| `GET` | `/v1/analyses/{id}/findings` | Filtered findings for an analysis run |
| `GET` | `/v1/analyses/{id}/tests` | Test runs associated with the analyzed commit |
| `POST` | `/v1/commits/{id}/tests` | Import normalized JSON CI test run |
| `POST` | `/v1/commits/{id}/tests/junit` | Import raw JUnit XML test report |
| `POST` | `/v1/commits/{id}/tests/sync-github` | Poll GitHub Actions workflow runs and test-report artifacts automatically |
| `GET` | `/v1/repositories/{id}/findings` | Repository-wide findings with filters |
| `GET` | `/v1/findings/{id}` | Finding detail, origin candidates, and feedback history |
| `PATCH` | `/v1/findings/{id}/review` | Confirm, dismiss, or reopen a finding |
| `GET` | `/v1/findings/{id}/explanation` | Evidence-grounded AI or deterministic explanation |
| `PATCH` | `/v1/origin-candidates/{id}` | Validate or dismiss an origin candidate |
| `GET` | `/v1/comparisons?baseline_commit_id=&current_commit_id=` | Compare findings & test transitions |
| `GET` | `/v1/repositories/{id}/regressions` | List comparisons and regressions |
| `GET` | `/v1/repositories/{id}/reports` | Filtered quality report and suggestions |
| `POST` | `/v1/events/github` | GitHub webhook push ingestion with HMAC & delivery dedup |
| `GET` | `/v1/repositories/{id}/deliveries` | Recent webhook delivery statuses |
