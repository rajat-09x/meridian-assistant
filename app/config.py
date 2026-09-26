from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "info"

    llm_provider: Literal["mock", "openai", "ollama", "anthropic"] = "mock"
    llm_model: str | None = None
    llm_base_url: str | None = None
    llm_timeout_seconds: float = Field(10.0, gt=0)
    chat_timeout_seconds: float = Field(15.0, gt=0)
    # Anthropic output_config.effort; set empty for models without effort support.
    llm_effort: str = "low"
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None

    mock_latency_seconds: float = Field(0.0, ge=0)
    mock_failure_rate: float = Field(0.2, ge=0, le=1)
    mock_seed: int | None = None

    database_path: str = "meridian.db"
    # Built React app (frontend/dist by default). Served at / when it exists.
    ui_dist_path: str | None = None
    worker_count: int = Field(4, ge=1)
    max_attempts: int = Field(3, ge=1)
    retry_backoff_seconds: float = Field(0.5, gt=0)
