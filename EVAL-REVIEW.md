# EVAL-REVIEW — Bugify Local AI Evaluation & Push-Readiness Audit

**Date:** 2026-12-28  
**Scope:** Bugify repository intelligence platform (Phases 1–19), with focus on the self-hosted **Ollama** AI pipeline (`services/backend/app/ai/`)  
**Overall Verdict:** **PASS WITH MINOR GAPS — READY TO COMMIT & PUSH**

---

## Evaluation Dimension Coverage

| Dimension | Status | Evidence |
|---|---|---|
| **Structured Output Schema Validation** | COVERED | `StructuredExplanationPayload` Pydantic validation on Ollama `format` JSON responses; invalid JSON / non-object tested in `test_ollama_missing_model_and_invalid_structured_output` & `test_ai_service_reference_verification_and_invalid_json_fallback`. |
| **Hallucination / Citation Grounding** | COVERED | `_verify_references()` marks cited paths/SHAs/findings `verified=true` only if present in supplied evidence; hallucinated filename `nonexistent_hallucinated.py` verified as `verified=false`. |
| **No Paid-Provider / Cloud Fallback** | COVERED | `app/ai/config.py` blocks unsupported providers (`openai`, `anthropic`, `gemini`, `openrouter`, `openai_compatible`), proprietary domains, and `:cloud` / `-cloud` tags; workspace scan confirms zero active references. |
| **Runtime Unavailable & Model Missing** | COVERED | Explicit `RuntimeUnavailableError` and `ModelNotFoundError` states; `GET /v1/ai/status` reports `unavailable` / `model_missing` / `available` with actionable setup guidance. |
| **Deterministic Preservation on Failure** | COVERED | `test_runtime_unavailable_preserves_deterministic_findings` proves static findings remain intact and `deterministic-fallback` summary is stored with explicit uncertainty label. |
| **Bounded Retries & Timeout Handling** | COVERED | `test_ollama_bounded_retries_and_timeout` asserts exact `1 + max_retries` attempts with exponential backoff and explicit connect/read timeouts; `threading.BoundedSemaphore` enforces `LLM_MAX_CONCURRENCY`. |
| **Context Bounding & Privacy Controls** | COVERED | Prompt context truncated to `LLM_MAX_CONTEXT_CHARS`; `INCLUDE_CODE_IN_LOCAL_PROMPTS=false` withholds raw code snippets; zero unrelated repo files sent. |
| **Human-in-the-Loop & Uncertainty Labels** | COVERED | Findings label `observed` vs `inferred` and `confidence`; UI separates `Observations` from `Hypotheses (inferred)` and marks suggested actions as unverified / review required. |
| **Live Local Model Smoke Verification** | COVERED | `test_live_ollama_runtime_smoke` verified on host **RTX 3050 Laptop GPU (4096 MiB VRAM)** with `qwen2.5-coder:3b` (`2,152 MiB` used, cold load `82.02s`, warm reanalysis `26.12s`, 3/3 verified refs). |
| **Golden Dataset Quality / Semantic Accuracy Evals** | MISSING | No labeled multi-commit golden benchmark evaluating summary accuracy, root-cause recall, or false-positive rate across multiple model sizes (`1.5b` vs `3b` vs `7b`). |
| **Prompt Injection Resilience Eval** | MISSING | No automated test verifying that adversarial comments inside analyzed code/commit messages cannot override JSON schema or inject fabricated references. |
| **PostgreSQL + Valkey Live Runtime Eval** | PARTIAL | CI job `postgres-valkey-smoke` is authored in `.github/workflows/ci.yml` (`postgres:16-alpine` + `valkey/valkey:8-alpine`), but not yet executed on this host (no Docker CLI). |
| **Playwright E2E Browser Run** | PARTIAL | Spec `apps/dashboard/e2e/dashboard.spec.ts` covers all 7 routes, but Playwright browsers are not installed locally. |

---

## Score Summary

- **Covered:** 9 / 13 dimensions (**69%**)
- **Partial:** 2 / 13 dimensions (**15%**) — CI & Playwright specs authored, awaiting CI/browser runner
- **Missing:** 2 / 13 dimensions (**15%**) — golden accuracy dataset & prompt-injection eval suite
- **Security / Secret Hygiene:** **PASS** — zero leaked credentials, API keys, `.db` files, or build artifacts tracked by Git.

---

## Remediation Plan (Post-Push / Phase 20)

1. **P1 — Prompt-injection fixture test:** Add a commit containing malicious instructions in code comments/commit messages and assert JSON schema validity + citation verification still hold with zero fabricated references.
2. **P1 — Run GitHub Actions CI after first push:** Confirm `backend-and-mcp`, `postgres-valkey-smoke`, `dashboard`, and `vscode-extension` turn green on GitHub.
3. **P2 — Golden eval dataset (`tests/evals/`):** Create 10 labeled fixture commits (Python/JS/TS) measuring JSON parse rate, citation precision, and finding-recall across `qwen2.5-coder:1.5b` and `qwen2.5-coder:3b`.
4. **P2 — Local Playwright verification:** Run `npx playwright install && npm run test:e2e` in `apps/dashboard` against the live dashboard.
5. **P2 — Retention & auth admin UI:** Wire `ANALYSIS_RETENTION_DAYS` into a scheduled cleanup task and add `/v1/auth/scopes` management UI before multi-user production deployment.
