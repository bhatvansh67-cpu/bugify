from __future__ import annotations

import json
import os

import httpx
import pytest
from sqlalchemy import select

from app.ai import (
    AIConfig,
    InferenceTimeoutError,
    InvalidStructuredOutputError,
    ModelNotFoundError,
    RemoteEndpointDisallowedError,
    RuntimeUnavailableError,
    StructuredGenerationRequest,
    TextGenerationRequest,
    UnsupportedProviderError,
    generate_explanation,
    get_ai_status,
)
from app.ai.providers.ollama import OllamaProvider
from app.models import AnalysisRun, Finding
from app.services.github import connect_repository, ingest_push_event
from app.services.pipeline import run_analysis_pipeline
from datetime import datetime, timezone


def _mock_transport(handler):
    return httpx.MockTransport(handler)


def test_provider_config_validation_blocks_paid_and_cloud_endpoints():
    # Valid local configs
    assert AIConfig(provider="ollama", base_url="http://localhost:11434", model="qwen2.5-coder:3b").validate().provider == "ollama"
    assert AIConfig(provider="ollama", base_url="http://ollama:11434", model="qwen2.5-coder:3b").validate().base_url == "http://ollama:11434"
    assert AIConfig(provider="ollama", base_url="http://127.0.0.1:11434", model="qwen2.5-coder:1.5b").validate().model == "qwen2.5-coder:1.5b"

    # Unsupported providers rejected (no silent OpenAI fallback!)
    for bad in ("openai", "anthropic", "gemini", "openrouter", "openai_compatible"):
        with pytest.raises(UnsupportedProviderError):
            AIConfig(provider=bad, base_url="http://localhost:11434", model="qwen2.5-coder:3b").validate()

    # Hosted commercial endpoints rejected even if provider='ollama'
    for remote in (
        "https://api.openai.com/v1",
        "https://api.anthropic.com",
        "https://generativelanguage.googleapis.com",
        "https://openrouter.ai/api/v1",
        "https://example-hosted-gpu.com",
    ):
        with pytest.raises(RemoteEndpointDisallowedError):
            AIConfig(provider="ollama", base_url=remote, model="qwen2.5-coder:3b").validate()

    # Cloud model tags rejected
    with pytest.raises(ValueError, match="Cloud model tag"):
        AIConfig(provider="ollama", base_url="http://localhost:11434", model="qwen3-coder:480b-cloud").validate()


def test_ollama_successful_text_and_structured_generation():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={"models": [{"name": "qwen2.5-coder:3b", "size": 1900000000, "details": {"parameter_size": "3B", "quantization_level": "Q4_K_M"}}]},
            )
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "qwen2.5-coder:3b"}]})
        if request.url.path == "/api/chat":
            body = json.loads(request.content)
            assert body["stream"] is False
            if body.get("format"):
                content = json.dumps({"summary": "ok", "observations": ["obs"], "hypotheses": [], "evidence_references": [], "suggested_actions": [], "confidence": "medium", "uncertainty": "", "limitations": []})
            else:
                content = "plain text summary"
            return httpx.Response(
                200,
                json={"model": "qwen2.5-coder:3b", "message": {"role": "assistant", "content": content}, "prompt_eval_count": 40, "eval_count": 20},
            )
        return httpx.Response(404)

    cfg = AIConfig(provider="ollama", base_url="http://localhost:11434", model="qwen2.5-coder:3b", max_retries=0).validate()
    provider = OllamaProvider(cfg, transport=_mock_transport(handler))

    health = provider.check_health()
    assert health.status == "available"
    assert health.model_available is True
    assert health.installed_models[0].parameter_size == "3B"

    txt = provider.generate_text(TextGenerationRequest(system_prompt="sys", user_prompt="hi"))
    assert txt.content == "plain text summary"
    assert txt.token_usage["total_tokens"] == 60

    structured = provider.generate_structured(StructuredGenerationRequest(system_prompt="sys", user_prompt="hi", json_schema={"type": "object"}))
    assert structured.parsed["summary"] == "ok"


def test_ollama_missing_model_and_invalid_structured_output():
    def missing_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "other-model:latest"}]})
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        if request.url.path == "/api/chat":
            return httpx.Response(404, json={"error": "model 'qwen2.5-coder:3b' not found"})
        return httpx.Response(404)

    cfg = AIConfig(provider="ollama", base_url="http://localhost:11434", model="qwen2.5-coder:3b", max_retries=0).validate()
    provider = OllamaProvider(cfg, transport=_mock_transport(missing_handler))
    health = provider.check_health()
    assert health.status == "model_missing"
    assert "ollama pull qwen2.5-coder:3b" in (health.guidance or "")
    with pytest.raises(ModelNotFoundError):
        provider.generate_text(TextGenerationRequest(system_prompt="s", user_prompt="u"))

    def bad_json_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"model": "qwen2.5-coder:3b", "message": {"content": "not json {"}})

    bad_provider = OllamaProvider(cfg, transport=_mock_transport(bad_json_handler))
    with pytest.raises(InvalidStructuredOutputError):
        bad_provider.generate_structured(StructuredGenerationRequest(system_prompt="s", user_prompt="u"))


def test_ollama_bounded_retries_and_timeout():
    attempts = {"count": 0}

    def timeout_handler(_request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        raise httpx.ReadTimeout("timed out")

    cfg = AIConfig(provider="ollama", base_url="http://localhost:11434", model="qwen2.5-coder:3b", max_retries=2, timeout_seconds=1.0).validate()
    provider = OllamaProvider(cfg, transport=_mock_transport(timeout_handler))
    with pytest.raises(InferenceTimeoutError):
        provider.generate_text(TextGenerationRequest(system_prompt="s", user_prompt="u"))
    assert attempts["count"] == 3  # 1 initial + 2 bounded retries


def test_runtime_unavailable_preserves_deterministic_findings(db_session):
    def down_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    cfg = AIConfig(provider="ollama", base_url="http://localhost:11434", model="qwen2.5-coder:3b", max_retries=0).validate()
    down_provider = OllamaProvider(cfg, transport=_mock_transport(down_handler))

    status = get_ai_status(db=db_session, provider=down_provider)
    assert status["status"] == "unavailable"

    repo = connect_repository(db_session, owner="acme", name="offline", provider_repo_id="off-1", default_branch="main")
    ingest_push_event(
        db_session,
        delivery_id="off-d1",
        event_type="push",
        payload={
            "ref": "refs/heads/main",
            "before": "0" * 40,
            "after": "a" * 40,
            "repository": {"id": "off-1", "owner": {"login": "acme"}, "name": "offline"},
            "commits": [
                {
                    "id": "a" * 40,
                    "message": "commit with bare except",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "author": {"name": "Dev", "email": "dev@example.com"},
                    "files": [{"path": "x.py", "status": "added", "content": "def f(a=[]):\n    try:\n        return a\n    except:\n        return None\n"}],
                }
            ],
        },
    )
    run = db_session.scalar(select(AnalysisRun))
    run_analysis_pipeline(db_session, run.id, generate_ai=True, llm_provider=down_provider)
    findings = list(db_session.scalars(select(Finding).where(Finding.analysis_id == run.id)))
    assert len(findings) >= 2
    assert run.explanations[0].status == "unavailable"
    assert run.explanations[0].model_id == "deterministic-fallback"


def test_ai_status_endpoint(client):
    resp = client.get("/v1/ai/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["provider"] == "ollama"
    assert data["configured_model"] == "qwen2.5-coder:3b"
    assert data["status"] == "unavailable"
    assert "api_key" not in data


@pytest.mark.skipif(os.getenv("RUN_LIVE_OLLAMA_TESTS") != "1", reason="Live Ollama test skipped unless RUN_LIVE_OLLAMA_TESTS=1")
def test_live_ollama_runtime_smoke():
    cfg = AIConfig(provider="ollama", base_url=os.getenv("LLM_BASE_URL", "http://localhost:11434"), model=os.getenv("LLM_MODEL", "qwen2.5-coder:3b")).validate()
    provider = OllamaProvider(cfg)
    health = provider.check_health()
    assert health.status == "available", health.message
    res = provider.generate_text(TextGenerationRequest(system_prompt="Reply concisely.", user_prompt="Say OK."))
    assert res.content
