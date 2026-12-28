from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "backend"))
sys.path.insert(0, str(ROOT / "services" / "mcp"))
sys.path.insert(0, str(ROOT / "services"))

from app.config import get_settings
from app.database import Base, get_engine, get_session_factory, reset_database_state
from app.main import create_app


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_bugify.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("CELERY_TASK_ALWAYS_EAGER", "true")
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:19999")
    monkeypatch.setenv("LLM_MODEL", "qwen2.5-coder:3b")
    monkeypatch.setenv("LLM_MAX_RETRIES", "0")
    monkeypatch.setenv("LLM_CONNECT_TIMEOUT_SECONDS", "1")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "2")
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "")
    monkeypatch.setenv("ANALYZER_MODE", "builtin")
    get_settings.cache_clear()
    reset_database_state(db_url)
    Base.metadata.create_all(bind=get_engine())
    yield db_url
    get_settings.cache_clear()


@pytest.fixture()
def client(isolated_env):
    app = create_app()
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db_session(isolated_env):
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
