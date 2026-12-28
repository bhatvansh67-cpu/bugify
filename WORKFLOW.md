# Bugify — AI-Powered Git Repository Intelligence Platform

> See [WORKFLOW.md](WORKFLOW.md) for the live phase status, task checklists, technology decisions, and verification log.

## Project Summary

**Bugify** connects GitHub repositories, ingests pushes and diffs, builds revision-specific code context with Tree-sitter (**Python**, **JavaScript**, **TypeScript**), runs normalized static quality analysis, compares CI test outcomes to detect regressions, ranks candidate introducing commits, generates evidence-grounded AI explanations, and exposes the same durable data across a **Next.js Web Dashboard**, a **VS Code Extension**, a **FastAPI REST API**, and an **MCP Server**.

## Current Phase

**Phase 19 — Geist Design System & Vercel UI/UX Polish** (Completed)

---

## Architecture

```text
GitHub (App / API / Webhooks) ──► FastAPI Backend (/v1/events/github)
                                        │
                                        ├──► PostgreSQL (durable state, history, jobs, findings, reports)
                                        ├──► Redis ──► Celery Worker (ingestion, analysis, ai queues)
                                        │                 ├── Context Engine (Tree-sitter: Python, JS, TS)
                                        │                 ├── Analyzer Adapter (Semgrep + built-in static rules)
                                        │                 ├── Regression & Origin Engine
                                        │                 └── AI Service (LLM provider abstraction)
                                        │
Web Dashboard (Next.js) ────────────────┤
VS Code Extension (TypeScript) ─────────┤
MCP Server (read-oriented tools) ───────┘ (reuses backend application services)
```

## Technology Decisions

| Area | Selected | Rationale |
|---|---|---|
| **Web Frontend** | Next.js 15, React 19, TypeScript, Tailwind CSS, Geist Sans/Mono | Integrated routing, restrained Vercel/Geist developer UI, light & dark themes. |
| **VS Code Extension** | TypeScript, VS Code Extension API | Native Activity Bar tree views, commands, theme-aware webview detail panel, revision-checked diagnostics. |
| **Backend API** | Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic | Typed OpenAPI interface with domain logic shared across API, worker, and MCP. |
| **Database** | PostgreSQL 16 (production/Docker); portable SQLAlchemy types (SQLite test option) | Migrations verified on SQLite; standard portable column types ready for PostgreSQL. |
| **Background Jobs** | Celery + Redis (durable status persisted in PostgreSQL) | Explicit idempotent queues (`ingestion`, `analysis`, `ai`) and bounded exponential backoff. |
| **Code Parsing** | Tree-sitter (Python, JavaScript, TypeScript) | Pinned grammars extract functions, classes, interfaces, imports, calls, and ranges; AST/regex fallbacks labeled explicitly. |
| **Quality Analyzer** | `AnalyzerAdapter` with `SemgrepAdapter` + `BuiltInStaticAnalyzer` | Avoids operating a separate SonarQube server; deterministic built-in rules run when Semgrep CLI is absent. |
| **AI Integration** | `LocalLLMProvider` ABC + native `OllamaProvider` (`qwen2.5-coder:3b` default, Apache 2.0) | Zero paid API keys; strict local-only endpoint & cloud-tag rejection; bounded concurrency/retries; deterministic fallback. |
| **Message Broker** | Valkey 8 (`valkey/valkey:8-alpine`, BSD-3-Clause) | Drop-in wire-compatible open-source replacement for Redis 7.4+ (RSALv2/SSPLv1). |
| **Quality Analyzer** | `BuiltInStaticAnalyzer` default (`ANALYZER_MODE=builtin`); optional `SemgrepAdapter` | Avoids Semgrep Rules License v.1.0 SaaS/redistribution restrictions by default. |
| **VCS Integration** | GitHub REST API (`httpx`) + HMAC webhook verification | Idempotent delivery tracking, push ingestion, branch monitoring, disconnect support. |
| **MCP Server** | Official Python `mcp` SDK v2 (`MCPServer`, stdio) | Reuses backend services directly with identical `AuthContext` access enforcement. |
| **Deployment** | Docker + Docker Compose + GitHub Actions CI | Cloud-agnostic local orchestration and automated CI workflows. |

---

## Implementation Phases

| Phase | Name | Status | Verification Summary |
|---|---|---|---|
| 1 | Project Foundation | Completed | Repo structure, `.venv`, FastAPI `/health`, Celery `ping` task, Dockerfiles, `compose.yaml`, `.env.example`, `README.md`. |
| 2 | Database and Domain Models | Completed | All 15 domain entities + `AccessScope`, Alembic `0001_initial_schema` upgraded cleanly, duplicate commit constraint verified. |
| 3 | GitHub Integration | Completed | `HttpxGitHubAdapter`, HMAC verification, connect/disconnect, branch sync, idempotent push delivery dedup verified. |
| 4 | Background Processing | Completed | Celery queues (`ingestion`, `analysis`, `ai`), durable `AnalysisRun` states, bounded retries, manual reanalysis preserving history. |
| 5 | Repository Context Engine | Completed | Tree-sitter Python & TypeScript parsing verified, hash-based cache reuse, unsupported files marked cleanly. |
| 6 | Code Quality Analysis Engine | Completed | `AnalyzerAdapter`, `SemgrepAdapter`, `BuiltInStaticAnalyzer` (correctness, complexity, duplication, maintainability, performance), review workflow. |
| 7 | Test Results and Regression Detection | Completed | Normalized JSON + JUnit XML parser, missing vs failed distinction, incompatible env marked `uncertain`, regression test passed. |
| 8 | Bug Origin and Root Cause Insights | Completed | Historical commit ranking with file/symbol/test evidence, uncertainty labels, human validation endpoint verified. |
| 9 | AI Analysis Service | Completed | `OpenAICompatibleProvider`, bounded context, JSON schema validation, hallucinated citation marked `verified=false`, invalid JSON fallback preserves findings. |
| 10 | FastAPI Application Interface | Completed | Full `/v1/*` routes, pagination, filtering, auth scopes, error envelopes, OpenAPI, E2E tests passed. |
| 11 | Web Dashboard | Completed | All 7 screens (Overview, Commits, Commit Details, Findings, Regressions, Reports, Settings), Geist light/dark themes, `tsc --noEmit` passed, `next build` passed (9/9 routes). |
| 12 | VS Code Extension | Completed | Manifest, Activity Bar views, 6 commands, typed API client, stale-HEAD check, diagnostics, theme-aware detail panel, `tsc -p ./` passed. |
| 13 | MCP Server | Completed | 8 read-oriented tools on `mcp.server.MCPServer`, parity & access-control tests passed. |
| 14 | Developer Reports and Suggestions | Completed | Filtered reports, recurring findings, regression history, measured deltas, evidence-linked suggestions, methodology notes verified. |
| 15 | End-to-End Verification | Completed | `pytest tests/integration/test_platform.py -v` passed 8/8 tests including full API + MCP parity + disconnect + reanalysis. |
| 16 | Deployment and Documentation | Completed | Dockerfiles (backend, worker, dashboard, mcp), `compose.yaml`, `.github/workflows/ci.yml`, `README.md`, `docs/architecture/`, `docs/api/`, `docs/development/`. |
| 17 | Open-Source, Self-Hosted AI Transition (A–F) | Completed | Removed `OpenAICompatibleProvider` & `LLM_API_KEY`; built `services/backend/app/ai/` with native `OllamaProvider`; swapped Redis for **Valkey 8** (BSD-3-Clause); added optional `ollama` profile in `compose.yaml`; added `GET /v1/ai/status` & Dashboard Local AI Settings panel; live verified on RTX 3050 (`qwen2.5-coder:3b`, 2,152 MiB VRAM, 26.12s warm reanalysis). |
| 18 | CI Poller, Postgres/Valkey CI, Test Suites & `/compare` (FR-10) | Completed | Added GitHub Actions workflow-run/artifact poller (`sync_github_actions_test_runs`, `POST /v1/commits/{id}/tests/sync-github`, Celery task); added `postgres-valkey-smoke` & `ollama-smoke` jobs to `.github/workflows/ci.yml`; built `/compare` side-by-side & unified diff screen + `file_diffs` backend API; added Vitest/RTL, Playwright E2E spec, and VS Code `BugifyApiClient` unit tests (3 passed). |
| 19 | Geist Design System & Vercel UI/UX Polish | Completed | Refined semantic light/dark & diff tokens (`globals.css`, `tailwind.config.ts`) + `scroll-padding-top` focus clearance; added shared `PageHeader`, `CodeDiffViewer` (Split/Unified + copy path), `PartialBanner`, and `LoadingMetricStrip`; upgraded `AppShell` (grouped nav, distinct `FileDiff` icon, findings badge, skip-to-content link, Escape-to-close drawer, live status dot); polished Overview commit timeline, Commits, Commit Details, Findings split-pane, Regressions, Compare, Reports, and Settings. Verified `tsc --noEmit` (0 errors), Vitest (7/7 passed), and `next build` (10/10 routes built). |

---

## Unverified External Checks (No Live Credentials / Daemons on Host)

- **Live Ollama verification (2026-12-28):** Installed Ollama `0.40.26`, pulled `qwen2.5-coder:3b` (`3.1B`, `Q4_K_M`, `1,929,912,626` bytes, Apache 2.0). On **NVIDIA GeForce RTX 3050 Laptop GPU (4096 MiB VRAM)**: `memory.used = 2152 MiB / 4096 MiB`; `test_live_ollama_runtime_smoke` **PASSED** (cold load 82.02s); warm live reanalysis on commit `b2c3d4e` **completed in 26.12s** with `status="completed"`, `model_id="qwen2.5-coder:3b"`, and 3/3 verified citations.
- Live Docker Compose startup (`docker` CLI not installed on this host).
- Live PostgreSQL 16 & Valkey 8 container runtime verification (schema & Alembic migration verified on SQLite with portable SQLAlchemy types).
- Live Semgrep CLI execution (`semgrep` binary not installed on this host; `BuiltInStaticAnalyzer` verified).
- Live GitHub App / webhook delivery from GitHub.com (HMAC & payload ingestion verified with realistic fixtures).
- VS Code Extension Development Host manual UI check (TypeScript compilation verified cleanly).

---

## Progress Log

### 2026-12-28 — Phases 1–16 Implementation & Verification
- **Completed:** Implemented full Bugify platform across backend (`services/backend`), worker (`services/worker`), MCP server (`services/mcp`), shared types (`packages/shared-types`), Next.js dashboard (`apps/dashboard`), VS Code extension (`apps/vscode-extension`), seed script (`scripts/seed.py`), Dockerfiles, `compose.yaml`, CI workflow (`.github/workflows/ci.yml`), and docs (`README.md`, `docs/`).
- **Verification Performed:**
  - `pytest tests/integration/ -v` → **14 passed, 1 skipped** (live Ollama smoke test skipped cleanly because Ollama is not installed on this host).
  - Active paid-provider scan → **0 active references** (only the explicit host blocklist in `app/ai/config.py` and negative test cases in `test_local_ai.py`).
  - Celery worker `ping.apply(args=['smoke']).get()` → **ok**
  - `scripts/seed.py` against SQLite → **Seeded 3 commits & 3 analyses with real Tree-sitter + analyzer + regression + origin + deterministic AI pipeline**
  - `apps/vscode-extension`: `npm run compile` (`tsc -p ./`) → **0 errors**
  - `apps/dashboard`: `npm run typecheck` (`tsc --noEmit`) → **0 errors**; `npm run build` (`next build`) → **exit code 0, 9/9 static/dynamic routes built**.
- **Decisions / Conflicts:** Recorded all PRD/TRD open defaults (Next.js App Router, Semgrep + built-in fallback, Python/JS/TS initial grammars, OpenAI-compatible LLM provider, portable UUID/JSON schema).
