"""Factory for local self-hosted LLM providers (no paid/hosted fallbacks)."""

from __future__ import annotations

from app.ai.config import AIConfig, load_ai_config
from app.ai.contracts import LocalLLMProvider
from app.ai.exceptions import UnsupportedProviderError
from app.ai.providers.ollama import OllamaProvider


def create_provider(config: AIConfig | None = None) -> LocalLLMProvider:
    cfg = (config or load_ai_config()).validate()
    if cfg.provider == "ollama":
        return OllamaProvider(cfg)
    raise UnsupportedProviderError(cfg.provider)
