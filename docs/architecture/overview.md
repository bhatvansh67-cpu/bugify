# Architecture Overview

Bugify is organized around a shared Python domain layer in `services/backend/app/services/`, consumed identically by the **FastAPI API**, the **Celery Worker**, and the **MCP Server**. Both the **Next.js Dashboard** and the **VS Code Extension** read from the versioned `/v1/*` API.

## Data Flow

1. **Ingestion** (`services/backend/app/services/github.py`)
   - Validates `X-Hub-Signature-256` when `GITHUB_WEBHOOK_SECRET` is configured.
   - Records `EventDelivery(provider, provider_delivery_id)` to guarantee idempotent handling.
   - Creates `Commit` and `FileRevision` rows for added, modified, renamed, and deleted files.
   - Enqueues an `AnalysisRun` with status `queued`.

2. **Background Processing** (`services/worker/tasks.py` & `services/backend/app/services/pipeline.py`)
   - Celery routes tasks across `ingestion`, `analysis`, and `ai` queues.
   - Every run tracks durable state (`queued → running → completed | partial | failed`), `stage`, `attempt`, `retry_count`, `duration_ms`, and `partial_notes` in PostgreSQL.
   - Bounded exponential backoff retries transient failures without duplicating findings.

3. **Context Engine** (`services/backend/app/services/context_engine.py`)
   - Uses Tree-sitter grammars for **Python**, **JavaScript**, and **TypeScript** (with Python `ast` and JS/TS regex fallbacks recorded explicitly in `parser_engine`).
   - Reuses prior parsed symbols when `content_hash` and `language` match.
   - Marks non-target extensions (`md`, `json`, `yaml`, `sql`, etc.) as `unsupported` instead of failing the run.

4. **Code Quality Analyzer** (`services/backend/app/services/analyzer.py`)
   - Abstracts analyzer engines behind `AnalyzerAdapter`.
   - `BuiltInStaticAnalyzer` (default, `ANALYZER_MODE=builtin`) runs 100% project-owned deterministic rules for functional correctness, complexity, duplication, maintainability, and performance observations.
   - `SemgrepAdapter` is an optional CLI adapter (Semgrep CE engine is LGPL-2.1; official `semgrep-rules` use Semgrep Rules License v.1.0, which restricts bundling into commercial SaaS products).

5. **Regression & Origin Tracking** (`services/backend/app/services/regression.py`, `origin_tracker.py`)
   - Imports normalized JSON or JUnit XML CI test runs.
   - Compares runs by `stable_test_id` and environment keys; incompatible environments mark the comparison `uncertain`.
   - Missing or skipped tests are never classified as failures.
   - Ranks candidate introducing commits by file overlap, symbol match in diff/message, and test transition timing.

6. **Local AI Analysis Service** (`services/backend/app/ai/`)
   - Uses `LocalLLMProvider` ABC with native **`OllamaProvider`** (`/api/chat`, `/api/tags`, `/api/ps`). Zero proprietary LLM SDKs and no paid API fallbacks.
   - Configuration validation (`app/ai/config.py`) rejects unsupported providers, `:cloud` model tags, and non-local hosted endpoints (`api.openai.com`, `api.anthropic.com`, etc.).
   - Builds bounded evidence-only contexts controlled by `LLM_MAX_CONTEXT_CHARS` and `INCLUDE_CODE_IN_LOCAL_PROMPTS`.
   - Validates JSON responses against `StructuredExplanationPayload` and marks cited references `verified=true` only when present in supplied evidence.
   - Enforces concurrency limits (`LLM_MAX_CONCURRENCY`), explicit connect/read timeouts, bounded retries, and graceful degradation to deterministic summaries when offline or missing the model.

7. **Message Broker**
   - Uses **Valkey 8** (`valkey/valkey:8-alpine`, **BSD-3-Clause**) as a drop-in wire-compatible open-source broker for Celery.

7. **Database Entity Relationships**
   - `Repository` 1—N `Branch`, `Commit`
   - `Commit` 1—N `AnalysisRun`, `FileRevision`, `TestRun`
   - `FileRevision` 1—N `Symbol` 1—N `Relationship`
   - `AnalysisRun` 1—N `Finding`, `Explanation`
   - `Finding` 1—N `Feedback`, `OriginCandidate`
   - `TestRun` 1—N `TestResult`
   - `Comparison` links baseline & current `Commit` and 1—N `OriginCandidate`
   - `AccessScope` maps hashed API tokens to authorized repository IDs.
