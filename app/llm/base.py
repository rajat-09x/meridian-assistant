from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel

Role = Literal["system", "user", "assistant", "tool"]
ToolChoice = Literal["auto", "none"]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(slots=True)
class Message:
    role: Role
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    raw: Any = None  # provider-native assistant content, replayed as-is on the next turn

    @classmethod
    def system(cls, content: str) -> Message:
        return cls("system", content)

    @classmethod
    def user(cls, content: str) -> Message:
        return cls("user", content)

    @classmethod
    def assistant(
        cls, content: str = "", tool_calls: list[ToolCall] | None = None, raw: Any = None
    ) -> Message:
        return cls("assistant", content, tool_calls or [], raw=raw)

    @classmethod
    def tool(cls, tool_call_id: str, content: str) -> Message:
        return cls("tool", content, tool_call_id=tool_call_id)


@dataclass(slots=True)
class LLMResponse:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: Any = None


class LLMError(Exception):
    retryable = True


class LLMTimeoutError(LLMError):
    pass


class LLMUnavailableError(LLMError):
    """Connection problems, rate limits, 5xx."""


class LLMRequestError(LLMError):
    """The provider rejected the request (bad key, bad params). Retrying won't help."""

    retryable = False


class InvalidOutputError(LLMError):
    """The model answered, but not in the shape we asked for."""


def status_error(status_code: int, message: str) -> LLMError:
    """Map a provider's HTTP error status to our error types."""
    if status_code in (408, 409, 429) or status_code >= 500:
        return LLMUnavailableError(f"HTTP {status_code}: {message}")
    return LLMRequestError(f"HTTP {status_code}: {message}")


class LLMProvider(ABC):
    @abstractmethod
    async def complete(
        self,
        messages: list[Message],
        *,
        tools: list[ToolSpec] | None = None,
        tool_choice: ToolChoice = "auto",
        output_schema: type[BaseModel] | None = None,
    ) -> LLMResponse:
        """One model turn. Implementations raise LLMError subclasses, never SDK exceptions.

        `tool_choice="none"` keeps the tools visible (the history may reference them) but
        asks for a final answer. `output_schema` is the shape the caller will validate the
        reply against; providers may use it to request JSON output.
        """

    async def aclose(self) -> None:
        return None


class RealLLMProvider(LLMProvider):
    """Base for providers that call a real model API; LLM_PROVIDER picks the subclass."""

    _client: Any

    async def aclose(self) -> None:
        await self._client.close()
