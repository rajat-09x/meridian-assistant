from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "info"

    llm_provider: Literal["mock"] = "mock"
    chat_timeout_seconds: float = Field(15.0, gt=0)

    mock_latency_seconds: float = Field(0.0, ge=0)
