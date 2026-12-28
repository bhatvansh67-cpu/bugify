from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parents[3] / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "Bugify Repository Intelligence"
    log_level: str = "INFO"
    api_port: int = 8000
    cors_origins: str = "http://localhost:3000"

    # Authentication & Access Control
    auth_required: bool = False
    api_master_key: str = "dev-local-master-key-change-me"

    # Database
    database_url: str = "postgresql+psycopg://bugify:bugify@localhost:5432/bugify"

    # Redis & Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"
    celery_task_always_eager: bool = False
    analysis_max_retries: int = 3
    analysis_retry_backoff_seconds: int = 5

    # GitHub integration
    github_api_base_url: str = "https://api.github.com"
    github_token: str = ""
    github_webhook_secret: str = ""
    github_app_id: str = ""
    github_app_private_key_path: str = ""

    # Code quality analyzer
    # Default: builtin (100% project-owned rules). Set 'auto' or 'semgrep' only if
    # you accept Semgrep CE (LGPL-2.1) and the applicable rule-pack license.
    analyzer_mode: Literal["auto", "builtin", "semgrep"] = "builtin"
    semgrep_timeout_seconds: int = 60

    # Local self-hosted AI analysis service (strictly local; zero paid API keys required)
    llm_provider: str = "ollama"
    llm_base_url: str = "http://localhost:11434"
    llm_model: str = "qwen2.5-coder:3b"
    llm_timeout_seconds: int = 120
    llm_connect_timeout_seconds: int = 5
    llm_max_retries: int = 2
    llm_max_concurrency: int = 1
    llm_temperature: float = 0.1
    llm_max_context_chars: int = 12000
    include_code_in_local_prompts: bool = True

    # Retention
    analysis_retention_days: int = Field(default=90, ge=0)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
