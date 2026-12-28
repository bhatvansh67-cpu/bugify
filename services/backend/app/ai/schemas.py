"""Typed request, response, health, and structured output schemas for local AI."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class TextGenerationRequest(BaseModel):
    system_prompt: str
    user_prompt: str
    model: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1)


class TextGenerationResponse(BaseModel):
    content: str
    model_id: str
    provider: str
    duration_ms: int = 0
    token_usage: dict[str, int] = Field(default_factory=dict)


class StructuredGenerationRequest(BaseModel):
    system_prompt: str
    user_prompt: str
    json_schema: dict[str, Any] | None = None
    model: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1)


class StructuredGenerationResponse(BaseModel):
    raw_content: str
    parsed: dict[str, Any]
    model_id: str
    provider: str
    duration_ms: int = 0
    token_usage: dict[str, int] = Field(default_factory=dict)


class ModelInfo(BaseModel):
    name: str
    size_bytes: int | None = None
    parameter_size: str | None = None
    quantization_level: str | None = None
    family: str | None = None


class RuntimeHealth(BaseModel):
    status: Literal["available", "model_missing", "unavailable", "misconfigured"]
    provider: str
    base_url: str
    configured_model: str
    model_available: bool = False
    installed_models: list[ModelInfo] = Field(default_factory=list)
    loaded_models: list[str] = Field(default_factory=list)
    max_concurrency: int = 1
    message: str = ""
    guidance: str | None = None


class StructuredExplanationPayload(BaseModel):
    summary: str
    observations: list[str] = Field(default_factory=list)
    hypotheses: list[str] = Field(default_factory=list)
    evidence_references: list[str] = Field(default_factory=list)
    suggested_actions: list[str] = Field(default_factory=list)
    confidence: str = "uncertain"
    uncertainty: str = ""
    limitations: list[str] = Field(default_factory=list)
