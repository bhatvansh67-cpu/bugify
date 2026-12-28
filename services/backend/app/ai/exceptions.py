"""Typed exceptions for local AI inference failures."""


class InferenceError(RuntimeError):
    """Base error for local LLM inference operations."""

    def __init__(self, message: str, *, code: str = "inference_error", retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class UnsupportedProviderError(InferenceError):
    def __init__(self, provider: str) -> None:
        super().__init__(
            f"Unsupported LLM provider '{provider}'. Supported local providers: ollama.",
            code="unsupported_provider",
            retryable=False,
        )


class RemoteEndpointDisallowedError(InferenceError):
    def __init__(self, base_url: str) -> None:
        super().__init__(
            f"Refusing non-local LLM endpoint '{base_url}'. Configure a local or private self-hosted runtime "
            "(e.g., http://localhost:11434 or http://ollama:11434).",
            code="remote_endpoint_disallowed",
            retryable=False,
        )


class RuntimeUnavailableError(InferenceError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="runtime_unavailable", retryable=True)


class ModelNotFoundError(InferenceError):
    def __init__(self, model: str, base_url: str) -> None:
        super().__init__(
            f"Model '{model}' is not installed on local runtime at {base_url}. "
            f"Run: ollama pull {model}",
            code="model_not_found",
            retryable=False,
        )


class InferenceTimeoutError(InferenceError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="inference_timeout", retryable=True)


class InvalidStructuredOutputError(InferenceError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="invalid_structured_output", retryable=False)


class InsufficientMemoryError(InferenceError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="insufficient_memory", retryable=False)
