from pydantic import SecretStr

from app.config import Settings
from app.llm.base import LLMProvider
from app.llm.mock import MockLLMProvider

DEFAULT_MODELS = {"openai": "gpt-5.4-mini", "ollama": "llama3.2", "anthropic": "claude-opus-5"}
OLLAMA_URL = "http://localhost:11434/v1"


def create_provider(settings: Settings) -> LLMProvider:
    model = settings.llm_model or DEFAULT_MODELS.get(settings.llm_provider, "")
    timeout = settings.llm_timeout_seconds

    match settings.llm_provider:
        case "mock":
            return MockLLMProvider(
                latency=settings.mock_latency_seconds,
                failure_rate=settings.mock_failure_rate,
                seed=settings.mock_seed,
            )
        case "openai":
            from app.llm.openai_provider import OpenAIProvider

            return OpenAIProvider(
                model,
                api_key=_secret(settings.openai_api_key),
                base_url=settings.llm_base_url,
                timeout=timeout,
            )
        case "ollama":
            from app.llm.openai_provider import OpenAIProvider

            # Ollama ignores the key but the SDK requires one; temperature 0 steadies small models.
            return OpenAIProvider(
                model,
                api_key="ollama",
                base_url=settings.llm_base_url or OLLAMA_URL,
                timeout=timeout,
                temperature=0,
            )
        case "anthropic":
            from app.llm.anthropic_provider import AnthropicProvider

            return AnthropicProvider(
                model,
                api_key=_secret(settings.anthropic_api_key),
                base_url=settings.llm_base_url,
                timeout=timeout,
                effort=settings.llm_effort or None,
            )
    raise ValueError(f"unsupported LLM_PROVIDER {settings.llm_provider!r}")


def _secret(value: SecretStr | None) -> str | None:
    return value.get_secret_value() if value else None
