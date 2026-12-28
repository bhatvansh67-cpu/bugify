"""Validated configuration for strictly local, self-hosted LLM inference."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from urllib.parse import urlparse

from app.ai.exceptions import RemoteEndpointDisallowedError, UnsupportedProviderError
from app.config import get_settings

SUPPORTED_PROVIDERS = frozenset({"ollama"})
DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_OLLAMA_MODEL = "qwen2.5-coder:3b"
_LOCAL_SERVICE_HOSTNAMES = frozenset(
    {
        "localhost",
        "ollama",
        "llama-cpp",
        "llamacpp",
        "host.docker.internal",
    }
)


def is_local_or_private_endpoint(url: str) -> bool:
    """Return True only for loopback, RFC1918 private IPs, or local container service hostnames."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host in _LOCAL_SERVICE_HOSTNAMES or host.endswith((".local", ".internal")):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_private
    except ValueError:
        return False


def validate_ai_endpoint(base_url: str, *, allow_private_hostnames: bool = True) -> str:
    cleaned = base_url.rstrip("/")
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if not host or parsed.scheme not in {"http", "https"}:
        raise RemoteEndpointDisallowedError(cleaned)
    # Block well-known proprietary hosted inference endpoints unconditionally
    blocked_suffixes = (
        "openai.com",
        "anthropic.com",
        "googleapis.com",
        "openrouter.ai",
        "together.xyz",
        "groq.com",
        "fireworks.ai",
        "mistral.ai",
    )
    if any(host == s or host.endswith(f".{s}") for s in blocked_suffixes):
        raise RemoteEndpointDisallowedError(cleaned)
    if allow_private_hostnames and not is_local_or_private_endpoint(cleaned):
        raise RemoteEndpointDisallowedError(cleaned)
    return cleaned


@dataclass(frozen=True)
class AIConfig:
    provider: str = "ollama"
    base_url: str = DEFAULT_OLLAMA_BASE_URL
    model: str = DEFAULT_OLLAMA_MODEL
    timeout_seconds: float = 120.0
    connect_timeout_seconds: float = 5.0
    max_retries: int = 2
    max_concurrency: int = 1
    temperature: float = 0.1
    max_context_chars: int = 12000
    include_code_context: bool = True

    def validate(self) -> AIConfig:
        provider = self.provider.strip().lower()
        if provider not in SUPPORTED_PROVIDERS:
            raise UnsupportedProviderError(self.provider)
        validated_url = validate_ai_endpoint(self.base_url)
        if not self.model.strip():
            raise ValueError("LLM_MODEL must be a non-empty local model identifier.")
        lower_model = self.model.lower()
        if ":cloud" in lower_model or lower_model.endswith("-cloud") or "-cloud:" in lower_model:
            raise ValueError(f"Cloud model tag '{self.model}' is disallowed; use a locally installed model.")
        if self.timeout_seconds <= 0:
            raise ValueError("LLM_TIMEOUT_SECONDS must be positive.")
        if self.max_concurrency < 1:
            raise ValueError("LLM_MAX_CONCURRENCY must be at least 1.")
        return AIConfig(
            provider=provider,
            base_url=validated_url,
            model=self.model.strip(),
            timeout_seconds=self.timeout_seconds,
            connect_timeout_seconds=self.connect_timeout_seconds,
            max_retries=max(0, self.max_retries),
            max_concurrency=self.max_concurrency,
            temperature=self.temperature,
            max_context_chars=max(500, self.max_context_chars),
            include_code_context=self.include_code_context,
        )


def load_ai_config() -> AIConfig:
    settings = get_settings()
    return AIConfig(
        provider=settings.llm_provider,
        base_url=settings.llm_base_url,
        model=settings.llm_model,
        timeout_seconds=float(settings.llm_timeout_seconds),
        connect_timeout_seconds=float(settings.llm_connect_timeout_seconds),
        max_retries=settings.llm_max_retries,
        max_concurrency=settings.llm_max_concurrency,
        temperature=settings.llm_temperature,
        max_context_chars=settings.llm_max_context_chars,
        include_code_context=settings.include_code_in_local_prompts,
    ).validate()
