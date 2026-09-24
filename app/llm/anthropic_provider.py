from typing import TYPE_CHECKING, Any

import anthropic
from pydantic import BaseModel

from app.llm.base import (
    LLMProvider,
    LLMRequestError,
    LLMResponse,
    LLMTimeoutError,
    LLMUnavailableError,
    Message,
    ToolCall,
    ToolChoice,
    ToolSpec,
    status_error,
)

if TYPE_CHECKING:
    import httpx2

# Models whose safety-classifier refusals can be re-run server-side on a fallback model.
REFUSAL_FALLBACK_MODELS = {"claude-opus-5", "claude-fable-5-1"}
REFUSAL_FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider(LLMProvider):
    """Claude via the Messages API, with native JSON-schema output."""

    def __init__(
        self,
        model: str,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 10.0,
        max_tokens: int = 4096,
        effort: str | None = "low",
        http_client: "httpx2.AsyncClient | None" = None,
    ) -> None:
        self._model = model
        self._max_tokens = max_tokens
        self._effort = effort
        # Retries are the caller's job (worker backoff, chat fallback), so the SDK doesn't retry.
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=0,
            http_client=http_client,
        )

    async def complete(
        self,
        messages: list[Message],
        *,
        tools: list[ToolSpec] | None = None,
        tool_choice: ToolChoice = "auto",
        output_schema: type[BaseModel] | None = None,
    ) -> LLMResponse:
        params: dict[str, Any] = {}
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        if system:
            params["system"] = system
        if tools:
            params["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.parameters}
                for t in tools
            ]
            params["tool_choice"] = {"type": tool_choice}
        output_config: dict[str, Any] = {}
        if self._effort:
            output_config["effort"] = self._effort
        if output_schema is not None:
            schema = anthropic.transform_schema(output_schema)
            output_config["format"] = {"type": "json_schema", "schema": schema}
        if output_config:
            params["output_config"] = output_config
        if self._model in REFUSAL_FALLBACK_MODELS:
            params["betas"] = [REFUSAL_FALLBACK_BETA]
            params["fallbacks"] = "default"

        try:
            resp = await self._client.beta.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                messages=_messages(messages),
                **params,
            )
        except anthropic.APITimeoutError as exc:
            raise LLMTimeoutError(str(exc)) from exc
        except anthropic.APIConnectionError as exc:
            raise LLMUnavailableError(str(exc)) from exc
        except anthropic.APIStatusError as exc:
            raise status_error(exc.status_code, exc.message) from exc

        if resp.stop_reason == "refusal":
            category = getattr(resp.stop_details, "category", None)
            raise LLMRequestError(f"model declined the request (category={category})")

        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [
            ToolCall(b.id, b.name, b.input if isinstance(b.input, dict) else {})
            for b in resp.content
            if b.type == "tool_use"
        ]
        # Thinking blocks must go back unchanged alongside the tool results, so keep the turn.
        return LLMResponse(content=text, tool_calls=calls, raw=resp.content)

    async def aclose(self) -> None:
        await self._client.close()


def _messages(messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        if m.role == "system":
            continue
        if m.role == "tool":
            result = {"type": "tool_result", "tool_use_id": m.tool_call_id, "content": m.content}
            last = out[-1] if out else None
            # Results for parallel tool calls belong in a single user turn.
            if last and last["role"] == "user" and isinstance(last["content"], list):
                last["content"].append(result)
            else:
                out.append({"role": "user", "content": [result]})
        elif m.role == "assistant" and m.raw is not None:
            out.append({"role": "assistant", "content": m.raw})
        elif m.role == "assistant" and m.tool_calls:
            blocks: list[dict[str, Any]] = (
                [{"type": "text", "text": m.content}] if m.content else []
            )
            blocks += [
                {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
                for c in m.tool_calls
            ]
            out.append({"role": "assistant", "content": blocks})
        else:
            out.append({"role": m.role, "content": m.content})
    return out
