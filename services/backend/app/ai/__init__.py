"""Local, self-hosted open-source AI inference package for Bugify."""

from app.ai.config import AIConfig, load_ai_config
from app.ai.contracts import LocalLLMProvider
from app.ai.exceptions import (
    InferenceError,
    InferenceTimeoutError,
    InvalidStructuredOutputError,
    ModelNotFoundError,
    RemoteEndpointDisallowedError,
    RuntimeUnavailableError,
    UnsupportedProviderError,
)
from app.ai.providers import create_provider
from app.ai.schemas import (
    ModelInfo,
    RuntimeHealth,
    StructuredExplanationPayload,
    StructuredGenerationRequest,
    StructuredGenerationResponse,
    TextGenerationRequest,
    TextGenerationResponse,
)
from app.ai.service import build_deterministic_explanation, generate_explanation, get_ai_status

__all__ = [
    "AIConfig",
    "InferenceError",
    "InferenceTimeoutError",
    "InvalidStructuredOutputError",
    "LocalLLMProvider",
    "ModelInfo",
    "ModelNotFoundError",
    "RemoteEndpointDisallowedError",
    "RuntimeHealth",
    "RuntimeUnavailableError",
    "StructuredExplanationPayload",
    "StructuredGenerationRequest",
    "StructuredGenerationResponse",
    "TextGenerationRequest",
    "TextGenerationResponse",
    "UnsupportedProviderError",
    "build_deterministic_explanation",
    "create_provider",
    "generate_explanation",
    "get_ai_status",
    "load_ai_config",
]
