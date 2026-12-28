"""Provider-independent interface for local self-hosted LLM runtimes."""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.ai.schemas import (
    ModelInfo,
    RuntimeHealth,
    StructuredGenerationRequest,
    StructuredGenerationResponse,
    TextGenerationRequest,
    TextGenerationResponse,
)


class LocalLLMProvider(ABC):
    """Contract implemented by every local inference runtime adapter."""

    provider_name: str

    @abstractmethod
    def generate_text(self, request: TextGenerationRequest) -> TextGenerationResponse: ...

    @abstractmethod
    def generate_structured(self, request: StructuredGenerationRequest) -> StructuredGenerationResponse: ...

    @abstractmethod
    def check_health(self) -> RuntimeHealth: ...

    @abstractmethod
    def list_available_models(self) -> list[ModelInfo]: ...
