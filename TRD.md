# Technical Requirements Document
## AI-Powered Git Repository Intelligence Platform

**Version:** 1.0  
**Status:** Proposed architecture

## 1. Purpose and scope

This document translates the PRD into a proposed implementation for repository intelligence, functional code quality analysis, historical comparisons and MCP access. Technology selections below are proposals where alternatives remain open. No implementation or performance targets have been validated.

## 2. Technology choices

| Component | Proposed technology | Decision |
|---|---|---|
| Web | Next.js with React and TypeScript | Recommended for integrated routing; a React SPA is also viable. |
| API | Python, FastAPI | Selected |
| Quality analysis | Built-in static analyzer (default) + optional Semgrep CE | Default avoids rule-pack SaaS restrictions; Semgrep CE engine is LGPL-2.1, official rules are Semgrep Rules License v.1.0. |
| Parsing | Tree-sitter | Selected; Python, JavaScript, and TypeScript grammars pinned. |
| AI | Local self-hosted Ollama runtime (`qwen2.5-coder:3b` default, Apache 2.0) | Zero paid API keys; strict local-only endpoint validation; `llama.cpp` evaluated as future alternative. |
| Git integration | GitHub App and API (optional external sync) | Proposed for repository-scoped access and event delivery. |
| Storage | PostgreSQL | Selected for metadata, findings and relationships. |
| Jobs | Celery and Valkey (BSD-3-Clause) | Selected for asynchronous processing; Valkey replaces Redis 7.4+ for permissive licensing. |
| AI integration | MCP server | Exposes read-oriented intelligence tools. |
| Packaging | Docker | Use Compose locally; hosting remains open. |

## 3. Component architecture

- **Web client:** repository navigation, findings, comparisons and reports.
- **FastAPI:** authenticated application endpoints, repository access checks and job status.
- **GitHub adapter:** repository metadata, commits, diffs and available CI results.
- **Celery workers:** asynchronous ingestion, parsing, analysis and reporting.
- **Analysis adapter:** normalize supported functional and maintainability findings from the selected analyzer.
- **Context index:** Tree-sitter-derived symbols, imports and references at specific revisions.
- **AI service:** produce evidence-grounded summaries and hypotheses from bounded context.
- **MCP service:** expose authorized read operations using shared application services.
- **PostgreSQL:** durable state and history. Redis brokers tasks and may hold short-lived status data.

## 4. Processing workflow

1. Receive a GitHub push event and record its delivery identifier.
2. Resolve monitored branches and relevant commit identifiers.
3. Enqueue an idempotent analysis job for each commit.
4. Retrieve changed files and necessary surrounding context at the exact revision.
5. Parse supported files and update the revision-specific context index.
6. Run the quality adapter and normalize findings.
7. Attach available CI test results, which may arrive later.
8. Compare against the selected baseline and calculate finding and test changes.
9. Rank candidate introducing commits using relevant history and available evidence.
10. Request AI explanations with bounded evidence and persist results.
11. Publish status and expose results through the API and MCP.

## 5. Data model

| Entity | Key fields and relationships |
|---|---|
| Repository | id, GitHub installation and repository identifiers, name, monitoring settings |
| Commit | repository_id, SHA, parents, author, timestamp, message |
| Branch | repository_id, name, head SHA, monitoring status |
| Analysis | commit_id, baseline_id, analyzer version, status, timestamps, attempt |
| FileRevision | commit_id, path, content hash, language, parse status |
| Symbol | file_revision_id, name, kind, source range |
| Relationship | source symbol, target symbol, relation kind, resolution status |
| Finding | analysis_id, rule identifier, category, location, evidence, confidence, review status |
| TestRun | commit_id, provider run identifier, attempt, outcome, timestamp |
| TestResult | test_run_id, stable test identifier, outcome, failure summary |
| Comparison | baseline commit, current commit, finding and test changes |
| OriginCandidate | finding_id, candidate commit, evidence, rank |
| Explanation | analysis_id, evidence references, model identifier, generated content |
| Feedback | finding_id, user_id, disposition, timestamp |
| EventDelivery | provider delivery identifier, received time, processing status |

Use unique constraints for repository plus commit SHA and provider delivery identifiers. Version analysis runs so reanalysis preserves provenance.

## 6. API surface

Proposed versioned endpoints:

| Method | Path | Purpose |
|---|---|---|
| GET | /v1/repositories | List authorized repositories |
| POST | /v1/repositories/connect | Connect a GitHub repository |
| GET | /v1/repositories/{id}/commits | List commits |
| GET | /v1/commits/{id} | Commit details and status |
| POST | /v1/commits/{id}/analyses | Request reanalysis |
| GET | /v1/analyses/{id}/findings | List findings |
| GET | /v1/analyses/{id}/tests | Retrieve test outcomes |
| GET | /v1/comparisons | Compare baseline and current commits |
| GET | /v1/findings/{id}/explanation | Retrieve evidence and explanation |
| PATCH | /v1/findings/{id}/review | Record review disposition |
| GET | /v1/repositories/{id}/reports | Retrieve reports |
| POST | /v1/events/github | Receive GitHub events |

Return structured errors, pagination for lists and stable identifiers. Long-running requests return a job identifier and status location.

## 7. MCP interface

Proposed tools include list_repositories, get_commit_summary, list_findings, compare_commits, get_regressions, get_origin_candidates and get_repository_report.

Inputs should specify repository and commit identifiers where applicable. Responses include evidence references, analysis status and limitations. Enforce the same repository access checks used by the API. Keep the MVP read-oriented.

## 8. Analysis behavior

Normalize analyzer outputs into a shared finding format. Match findings across revisions using rule identity, symbol context and location changes where possible. Treat ambiguous matches as uncertain.

Compare tests using stable test identifiers and compatible environments. Report missing, skipped or flaky outcomes separately. Select a baseline from the relevant parent or last successful comparable run and show the choice to the user.

Origin tracking should rank historical candidates and explain supporting evidence. A candidate becomes confirmed only after validation. Preserve unavailable history and unresolved relationships as limitations.

## 9. AI integration

Send only relevant code excerpts and evidence to the configured LLM provider. Use structured output with validated fields for observations, hypotheses, references and suggestions. Record model and prompt versions, apply timeouts and track usage. If generation fails, retain deterministic analysis and expose the failure status.

## 10. Background processing

Use explicit states queued, running, completed, partial and failed. Make tasks idempotent, retry transient failures with bounded backoff and retain failure details. Store durable status in PostgreSQL. Reconcile delayed test results without duplicating findings.

## 11. Deployment

Build separate Docker images for web, API and workers. Use Docker Compose with PostgreSQL and Redis for local development. For production, choose a managed container host and managed data services if budget permits. Configure environment-specific settings and persistent database backups. Hosting provider, capacity and availability targets remain open.

## 12. Testing and verification

- Unit-test normalization, comparison and evidence formatting.
- Integration-test GitHub event ingestion, database persistence and worker execution.
- Use fixture repositories with known functional changes and test transitions.
- Test duplicate events, missing test results, failed jobs and reanalysis.
- Verify API and MCP results agree for the same authorized repository.
- Evaluate AI explanations against reviewed examples and track unsupported claims.
- Measure processing time and resource usage during pilot runs.

## 13. Observability and operations

Record structured job logs with repository, commit and analysis identifiers. Monitor queue depth, failure rate, processing duration and AI usage. Provide operational visibility into retries and partial results. Establish alert thresholds after baseline measurements.

## 14. Open decisions

- React SPA versus Next.js.
- Semgrep versus SonarQube for initial functional quality coverage.
- Initial language grammars and CI result providers.
- LLM provider, data retention and budget.
- Cloud hosting, scaling targets and disaster recovery objectives.
