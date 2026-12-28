# Bugify — AI-Powered Git Repository Intelligence Platform

Bugify is a **fully open-source, self-hosted** Git repository intelligence and code quality platform. It requires **no OpenAI, Anthropic, Gemini, or OpenRouter API keys** and **no paid inference subscriptions**.

It connects GitHub repositories (or accepts pushed fixture/webhook payloads), parses changed files with Tree-sitter (**Python**, **JavaScript**, **TypeScript**), runs deterministic static code quality analysis, detects CI test regressions, ranks candidate introducing commits, generates evidence-grounded explanations via a local **Ollama** runtime, and exposes identical data across:

- **Web Dashboard** (`apps/dashboard`) — Next.js 15, React 19, TypeScript, Tailwind CSS, Geist Sans/Mono
- **VS Code Extension** (`apps/vscode-extension`) — native tree views, commands, theme-aware detail panel
- **FastAPI Backend** (`services/backend`) — versioned `/v1/*` REST API, SQLAlchemy 2, Alembic migrations
- **Background Worker** (`services/worker`) — Celery + **Valkey** (BSD-3-Clause Redis drop-in)
- **MCP Server** (`services/mcp`) — 8 read-oriented tools reusing backend domain services

## Prerequisites

- **Docker & Docker Compose** (full stack: PostgreSQL 16 + Valkey 8 + optional Ollama)
- Or run directly with **Python 3.13+**, **Node.js 22+**, and optional host **Ollama**

## Quick Start (Docker Compose)

```bash
cp .env.example .env

# Core stack (deterministic analysis works immediately with zero AI downloads)
docker compose up -d --build

# Optional: include local self-hosted Ollama inference
docker compose --profile local-ai up -d ollama
docker compose exec ollama ollama pull qwen2.5-coder:3b
```

Services:
- Dashboard: `http://localhost:3000`
- Backend API & OpenAPI docs: `http://localhost:8000` / `http://localhost:8000/docs`
- Local AI status: `http://localhost:8000/v1/ai/status`
- PostgreSQL: `localhost:5432`
- Valkey (Redis-compatible broker): `localhost:6379`

## Local Development (Without Docker)

```powershell
# 1. Backend & Worker (SQLite + eager task dispatch)
python -m venv .venv
.\.venv\Scripts\activate
pip install -r services/backend/requirements.txt
alembic -c services/backend/alembic.ini -x db_url=sqlite:///./bugify_dev.db upgrade head
python -c "import sys; sys.path.insert(0, 'services/backend'); sys.path.insert(0, '.'); from scripts.seed import seed; seed('sqlite:///./bugify_dev.db')"
$env:DATABASE_URL="sqlite:///./bugify_dev.db"
$env:CELERY_TASK_ALWAYS_EAGER="true"
uvicorn app.main:app --reload --port 8000 --app-dir services/backend
```

```bash
# 2. Dashboard
cd apps/dashboard && npm install && npm run dev

# 3. VS Code Extension
cd apps/vscode-extension && npm install && npm run compile
```

## Testing & Verification

```bash
# All integration, migration, Tree-sitter, regression, local AI, API & MCP tests
pytest tests/integration/ -v

# Optional live Ollama smoke test (requires running Ollama + pulled model)
RUN_LIVE_OLLAMA_TESTS=1 pytest tests/integration/test_local_ai.py -k live -v

# Dashboard typecheck & production build
cd apps/dashboard && npm run typecheck && npm run build

# VS Code extension compile
cd apps/vscode-extension && npm run compile
```

## Documentation

- [WORKFLOW.md](WORKFLOW.md) — implementation phases, migration plan, licensing audit, verification log
- [Architecture Overview](docs/architecture/overview.md) — data flow, local AI package, database relationships
- [API Reference](docs/api/README.md) — `/v1/*` endpoints and error envelope
- [Self-Hosted Setup & Licensing Guide](docs/development/setup.md) — Ollama setup (Windows/Linux/macOS), model matrix, CPU/GPU, troubleshooting, license summary
