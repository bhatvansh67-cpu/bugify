# Development & Operations Guide (Self-Hosted & Open-Source)

Bugify requires **no paid AI APIs, no OpenAI/Anthropic/Gemini keys, and no inference subscriptions**. All AI explanations execute against a local, self-hosted runtime (**Ollama** by default).

## Local LLM Runtime Setup (Ollama)

### Evaluated Open-Source Coding Models

| Model Tag | Upstream Source | License | Params | Quant | Download | Approx RAM/VRAM | Native Context | Notes |
|---|---|---|---|---|---|---|---|---|
| `qwen2.5-coder:1.5b` | Qwen / Alibaba | **Apache 2.0** | 1.5B | Q4_K_M | ~1.0 GB | ~2–4 GB | 32K tokens | Ultra-light CPU/low-VRAM option |
| `qwen2.5-coder:3b` *(default)* | Qwen / Alibaba | **Apache 2.0** | 3B | Q4_K_M | ~1.9 GB | ~3 GB | 32K tokens | Fits 4 GB VRAM GPUs & standard laptops |
| `qwen2.5-coder:7b` | Qwen / Alibaba | **Apache 2.0** | 7.6B | Q4_K_M | ~4.7 GB | ~6 GB | 32K tokens | Higher-capacity option (≥8 GB VRAM recommended) |

> **License note:** All three Qwen2.5-Coder models are permissively licensed under **Apache 2.0**. Weights are **never** baked into Docker images or committed to Git. To increase Ollama's effective runtime context window above its default, create a custom `Modelfile` with `PARAMETER num_ctx 32768`.  
> **Alternative runtime:** `llama.cpp` (`llama-server`) can be evaluated if finer control over quantization or KV-cache allocation is needed; keep `LLM_BASE_URL` strictly local.  
> **Benchmarks:** No hardware inference latency benchmarks are claimed here because Ollama is not installed on this build host.

### Option A: Native Host Install (Recommended on Laptops with GPU)

**Windows PowerShell:**
```powershell
# Install Ollama from https://ollama.com/download/windows (or winget install Ollama.Ollama)
ollama serve
ollama pull qwen2.5-coder:3b
ollama list
```

**Linux / macOS:**
```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama serve
ollama pull qwen2.5-coder:3b
ollama list
```

Then configure `.env`:
```env
LLM_PROVIDER=ollama
LLM_BASE_URL=http://localhost:11434
LLM_MODEL=qwen2.5-coder:3b
LLM_TIMEOUT_SECONDS=120
LLM_MAX_CONCURRENCY=1
LLM_TEMPERATURE=0.1
```

### Option B: Docker Compose (`local-ai` Profile)

```bash
# Start Postgres, Valkey (BSD-3-Clause), Backend, Worker, Dashboard, and Ollama
docker compose --profile local-ai up -d --build

# Explicitly pull the model into the persistent ollama_data volume
docker compose exec ollama ollama pull qwen2.5-coder:3b

# Verify readiness via the backend diagnostics endpoint
curl http://localhost:8000/v1/ai/status
```

- **CPU-only:** Works by default with no GPU required (expect slower generation on larger models).
- **NVIDIA GPU:** Uncomment the `deploy.resources.reservations.devices` block under `ollama` in `compose.yaml` (requires NVIDIA Container Toolkit).
- **Swapping models:** Run `ollama pull <model>`, update `LLM_MODEL` in `.env`, and restart backend/worker containers.
- **Offline operation:** Once Python/npm packages, Docker images, and model weights are downloaded locally, static analysis, test comparison, origin tracking, dashboard, VS Code extension, MCP server, and local AI explanations run **completely offline**. (Only live GitHub webhooks/API sync and initial package/model downloads require internet.)

### Troubleshooting Local Inference

| Status | Meaning | Action |
|---|---|---|
| `unavailable` | Ollama endpoint unreachable | Start `ollama serve` or `docker compose --profile local-ai up -d ollama`. Verify `LLM_BASE_URL`. |
| `model_missing` | Runtime healthy, model absent | Run `ollama pull <LLM_MODEL>` (or `docker compose exec ollama ollama pull <LLM_MODEL>`). |
| `misconfigured` | Unsupported provider, `:cloud` tag, or remote URL | Set `LLM_PROVIDER=ollama`, a local/private `LLM_BASE_URL`, and a local model tag. |
| Timeout / OOM | Model too large for RAM/VRAM or slow CPU | Switch to `qwen2.5-coder:1.5b`, keep `LLM_MAX_CONCURRENCY=1`, or raise `LLM_TIMEOUT_SECONDS`. |

## Dependency Licensing Summary

| Component | License | Notes |
|---|---|---|
| FastAPI, Pydantic, SQLAlchemy, Alembic, Celery, httpx, Tree-sitter, Next.js, MCP SDK | MIT / Apache-2.0 / BSD | Permissive open source |
| PostgreSQL 16 | PostgreSQL License | Permissive open source |
| Valkey 8 *(replaces Redis 7.4+)* | **BSD-3-Clause** | Wire-compatible drop-in broker for Celery |
| Built-in Static Analyzer *(default)* | Project-owned | Zero external rule-pack restrictions |
| Semgrep CE *(optional)* | LGPL-2.1 (engine) / Semgrep Rules License v.1.0 (official rules) | Official rules restrict SaaS/redistribution; keep `ANALYZER_MODE=builtin` or supply your own open rules |
| Ollama | MIT | Self-hosted runtime |
| Qwen2.5-Coder 1.5B / 3B / 7B | Apache 2.0 | Permissive model weights |

## GitHub Integration Setup (Optional External Integration)

1. Create a GitHub App (or fine-grained PAT) with read access to repository metadata and contents.
2. Set `GITHUB_TOKEN` and `GITHUB_WEBHOOK_SECRET` in `.env`.
3. Point your webhook to `https://<your-host>/v1/events/github` for `push` events (`application/json`).

## MCP Client Configuration

```json
{
  "mcpServers": {
    "bugify": {
      "command": "python",
      "args": ["-m", "mcp_server.server"],
      "env": {
        "PYTHONPATH": "services/backend:services/mcp",
        "DATABASE_URL": "postgresql+psycopg://bugify:bugify@localhost:5432/bugify",
        "MCP_API_KEY": "<your-api-key>"
      }
    }
  }
}
```

## VS Code Extension Development & Packaging

```bash
cd apps/vscode-extension
npm install
npm run compile
# Press F5 in VS Code to launch Extension Development Host
npx @vscode/vsce package
```

## Backup, Recovery, and Monitoring

- **PostgreSQL backups:** `pg_dump -Fc bugify > backup_$(date +%F).dump` and verify restores with `pg_restore`.
- **Migrations:** `alembic -c services/backend/alembic.ini upgrade head`.
- **Structured logs:** JSON lines include `repository_id`, `commit_id`, `commit_sha`, `analysis_id`, `job_status`, `duration_ms`, `retry_count`, and `ai_status` (zero credentials logged).
