from app.config import Settings
from app.llm.base import LLMProvider
from app.llm.mock import MockLLMProvider


def create_provider(settings: Settings) -> LLMProvider:
    match settings.llm_provider:
        case "mock":
            return MockLLMProvider(
                latency=settings.mock_latency_seconds,
                failure_rate=settings.mock_failure_rate,
                seed=settings.mock_seed,
            )
    raise ValueError(f"unsupported LLM_PROVIDER {settings.llm_provider!r}")
