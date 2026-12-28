"""Native Ollama local inference adapter (no OpenAI SDK, no cloud tags)."""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any

import httpx

from app.ai.config import AIConfig, validate_ai_endpoint
from app.ai.contracts import LocalLLMProvider
from app.ai.exceptions import (
    InferenceError,
    InferenceTimeoutError,
    InsufficientMemoryError,
    InvalidStructuredOutputError,
    ModelNotFoundError,
    RuntimeUnavailableError,
)
from app.ai.schemas import (
    ModelInfo,
    RuntimeHealth,
    StructuredGenerationRequest,
    StructuredGenerationResponse,
    TextGenerationRequest,
    TextGenerationResponse,
)

logger = logging.getLogger(__name__)


def _extract_error_message(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        if isinstance(data, dict) and data.get("error"):
            return str(data["error"])
    except Exception:
        pass
    return resp.text[:300] or f"HTTP {resp.status_code}"


def _model_matches(configured: str, installed_names: list[str]) -> bool:
    if configured in installed_names:
        return True
    # Match Ollama default ':latest' tag when omitted
    if ":" not in configured and f"{configured}:latest" in installed_names:
        return True
    return False


class OllamaProvider(LocalLLMProvider):
    """Talks directly to the native Ollama REST API (`/api/chat`, `/api/tags`, `/api/ps`)."""

    provider_name = "ollama"

    def __init__(self, config: AIConfig, transport: httpx.BaseTransport | None = None) -> None:
        self.config = config
        self.base_url = validate_ai_endpoint(config.base_url)
        self._transport = transport
        self._semaphore = threading.BoundedSemaphore(value=max(1, config.max_concurrency))

    def _timeout(self, read_timeout: float | None = None) -> httpx.Timeout:
        return httpx.Timeout(
            connect=self.config.connect_timeout_seconds,
            read=read_timeout or self.config.timeout_seconds,
            write=10.0,
            pool=5.0,
        )

    def _client(self, read_timeout: float | None = None) -> httpx.Client:
        return httpx.Client(timeout=self._timeout(read_timeout), transport=self._transport)

    def list_available_models(self) -> list[ModelInfo]:
        try:
            with self._client(read_timeout=10.0) as client:
                resp = client.get(f"{self.base_url}/api/tags")
        except httpx.TimeoutException as exc:
            raise InferenceTimeoutError(f"Timed out listing models from Ollama at {self.base_url}.") from exc
        except httpx.HTTPError as exc:
            raise RuntimeUnavailableError(
                f"Local Ollama runtime is unreachable at {self.base_url}: {exc}"
            ) from exc

        if resp.status_code >= 400:
            raise RuntimeUnavailableError(f"Ollama /api/tags failed ({resp.status_code}): {_extract_error_message(resp)}")

        data = resp.json()
        models: list[ModelInfo] = []
        for item in data.get("models", []):
            details = item.get("details") or {}
            models.append(
                ModelInfo(
                    name=str(item.get("name", "")),
                    size_bytes=item.get("size"),
                    parameter_size=details.get("parameter_size"),
                    quantization_level=details.get("quantization_level"),
                    family=details.get("family"),
                )
            )
        return models

    def _list_loaded_models(self) -> list[str]:
        try:
            with self._client(read_timeout=5.0) as client:
                resp = client.get(f"{self.base_url}/api/ps")
            if resp.status_code == 200:
                return [str(m.get("name", "")) for m in resp.json().get("models", []) if m.get("name")]
        except Exception:
            pass
        return []

    def check_health(self) -> RuntimeHealth:
        try:
            installed = self.list_available_models()
        except InferenceError as exc:
            return RuntimeHealth(
                status="unavailable",
                provider=self.provider_name,
                base_url=self.base_url,
                configured_model=self.config.model,
                model_available=False,
                max_concurrency=self.config.max_concurrency,
                message=str(exc),
                guidance=f"Start Ollama locally (e.g., `ollama serve` or `docker compose --profile local-ai up -d ollama`) and pull `{self.config.model}`.",
            )

        names = [m.name for m in installed]
        available = _model_matches(self.config.model, names)
        loaded = self._list_loaded_models()
        if not available:
            return RuntimeHealth(
                status="model_missing",
                provider=self.provider_name,
                base_url=self.base_url,
                configured_model=self.config.model,
                model_available=False,
                installed_models=installed,
                loaded_models=loaded,
                max_concurrency=self.config.max_concurrency,
                message=f"Ollama is running, but model '{self.config.model}' is not installed.",
                guidance=f"Run: `ollama pull {self.config.model}`",
            )
        return RuntimeHealth(
            status="available",
            provider=self.provider_name,
            base_url=self.base_url,
            configured_model=self.config.model,
            model_available=True,
            installed_models=installed,
            loaded_models=loaded,
            max_concurrency=self.config.max_concurrency,
            message=f"Ollama is healthy and '{self.config.model}' is installed.",
        )

    def _chat(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str | None,
        temperature: float | None,
        max_tokens: int | None,
        format_spec: Any = None,
    ) -> dict[str, Any]:
        target_model = (model or self.config.model).strip()
        lower_model = target_model.lower()
        if ":cloud" in lower_model or lower_model.endswith("-cloud") or "-cloud:" in lower_model:
            raise InferenceError(f"Cloud model tag '{target_model}' is disallowed.", code="cloud_model_disallowed")

        options: dict[str, Any] = {
            "temperature": self.config.temperature if temperature is None else temperature,
        }
        if max_tokens is not None:
            options["num_predict"] = max_tokens

        payload: dict[str, Any] = {
            "model": target_model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "options": options,
        }
        if format_spec is not None:
            payload["format"] = format_spec

        acquired = self._semaphore.acquire(timeout=min(self.config.timeout_seconds, 30.0))
        if not acquired:
            raise InferenceTimeoutError(
                f"Local inference concurrency limit ({self.config.max_concurrency}) reached; request timed out waiting."
            )
        try:
            last_exc: InferenceError | None = None
            for attempt in range(self.config.max_retries + 1):
                try:
                    t0 = time.monotonic()
                    with self._client() as client:
                        resp = client.post(f"{self.base_url}/api/chat", json=payload)
                    duration_ms = int((time.monotonic() - t0) * 1000)

                    if resp.status_code == 404:
                        raise ModelNotFoundError(target_model, self.base_url)

                    if resp.status_code >= 400:
                        msg = _extract_error_message(resp)
                        lower = msg.lower()
                        if "not found" in lower and "model" in lower:
                            raise ModelNotFoundError(target_model, self.base_url)
                        if any(k in lower for k in ("memory", "oom", "out of memory", "requires more system memory")):
                            raise InsufficientMemoryError(
                                f"Insufficient memory to load model '{target_model}': {msg}"
                            )
                        raise RuntimeUnavailableError(f"Ollama /api/chat returned {resp.status_code}: {msg}")

                    data = resp.json()
                    data["_duration_ms"] = duration_ms
                    return data
                except (ModelNotFoundError, InsufficientMemoryError):
                    raise
                except httpx.TimeoutException as exc:
                    last_exc = InferenceTimeoutError(
                        f"Ollama request timed out after {self.config.timeout_seconds}s for model '{target_model}'."
                    )
                    logger.warning("Ollama timeout", extra={"retry_count": attempt, "ai_status": "timeout"})
                except httpx.HTTPError as exc:
                    last_exc = RuntimeUnavailableError(
                        f"Failed connecting to Ollama at {self.base_url}: {exc}"
                    )
                    logger.warning("Ollama connection error", extra={"retry_count": attempt, "ai_status": "unavailable"})
                except InferenceError as exc:
                    last_exc = exc
                    if not exc.retryable:
                        raise

                if attempt < self.config.max_retries:
                    time.sleep(min(0.25 * (2 ** attempt), 2.0))

            assert last_exc is not None
            raise last_exc
        finally:
            self._semaphore.release()

    def generate_text(self, request: TextGenerationRequest) -> TextGenerationResponse:
        data = self._chat(
            system_prompt=request.system_prompt,
            user_prompt=request.user_prompt,
            model=request.model,
            temperature=request.temperature,
            max_tokens=request.max_tokens,
        )
        content = ((data.get("message") or {}).get("content") or "").strip()
        prompt_tokens = int(data.get("prompt_eval_count") or 0)
        completion_tokens = int(data.get("eval_count") or 0)
        return TextGenerationResponse(
            content=content,
            model_id=str(data.get("model") or request.model or self.config.model),
            provider=self.provider_name,
            duration_ms=int(data.get("_duration_ms") or 0),
            token_usage={
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
        )

    def generate_structured(self, request: StructuredGenerationRequest) -> StructuredGenerationResponse:
        format_spec = request.json_schema if request.json_schema is not None else "json"
        data = self._chat(
            system_prompt=request.system_prompt,
            user_prompt=request.user_prompt,
            model=request.model,
            temperature=request.temperature,
            max_tokens=request.max_tokens,
            format_spec=format_spec,
        )
        raw = ((data.get("message") or {}).get("content") or "").strip()
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise InvalidStructuredOutputError(f"Ollama returned non-JSON structured output: {exc}") from exc
        if not isinstance(parsed, dict):
            raise InvalidStructuredOutputError("Ollama structured output must be a JSON object.")

        prompt_tokens = int(data.get("prompt_eval_count") or 0)
        completion_tokens = int(data.get("eval_count") or 0)
        return StructuredGenerationResponse(
            raw_content=raw,
            parsed=parsed,
            model_id=str(data.get("model") or request.model or self.config.model),
            provider=self.provider_name,
            duration_ms=int(data.get("_duration_ms") or 0),
            token_usage={
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
        )
