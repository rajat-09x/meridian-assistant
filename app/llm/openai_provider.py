import json
import logging
from typing import TYPE_CHECKING, Any

import openai
from pydantic import BaseModel

from app.llm.base import (
    LLMProvider,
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

logger = logging.getLogger(__name__)


class OpenAIProvider(LLMProvider):
    """Chat Completions API: OpenAI itself, or anything compatible with it (e.g. Ollama)."""

    def __init__(
        self,
        model: str,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 10.0,
        temperature: float | None = None,
        http_client: "httpx2.AsyncClient | None" = None,
    ) -> None:
        self._model = model
        self._temperature = temperature
        # Retries are the caller's job (worker backoff, chat fallback), so the SDK doesn't retry.
        self._client = openai.AsyncOpenAI(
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
        if tools:
            params["tools"] = [_tool(t) for t in tools]
            params["tool_choice"] = tool_choice
        # JSON-constrained output would block tool calls on some servers (Ollama), so only
        # ask for it when the model is expected to answer directly.
        if output_schema is not None and (not tools or tool_choice == "none"):
            params["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": output_schema.__name__,
                    "schema": output_schema.model_json_schema(),
                },
            }
        if self._temperature is not None:
            params["temperature"] = self._temperature

        try:
            resp = await self._client.chat.completions.create(
                model=self._model, messages=[_message(m) for m in messages], **params
            )
        except openai.APITimeoutError as exc:
            raise LLMTimeoutError(str(exc)) from exc
        except openai.APIConnectionError as exc:
            raise LLMUnavailableError(str(exc)) from exc
        except openai.APIStatusError as exc:
            raise status_error(exc.status_code, exc.message) from exc

        if not resp.choices:
            raise LLMUnavailableError("response had no choices")
        msg = resp.choices[0].message
        calls = [
            ToolCall(c.id, c.function.name, _arguments(c.function.arguments))
            for c in msg.tool_calls or []
            if c.type == "function"
        ]
        return LLMResponse(content=msg.content or "", tool_calls=calls)

    async def aclose(self) -> None:
        await self._client.close()


def _tool(spec: ToolSpec) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": spec.name,
            "description": spec.description,
            "parameters": spec.parameters,
        },
    }


def _message(m: Message) -> dict[str, Any]:
    if m.role == "tool":
        return {"role": "tool", "tool_call_id": m.tool_call_id, "content": m.content}
    if m.role == "assistant" and m.tool_calls:
        return {
            "role": "assistant",
            "content": m.content or None,
            "tool_calls": [
                {
                    "id": c.id,
                    "type": "function",
                    "function": {"name": c.name, "arguments": json.dumps(c.arguments)},
                }
                for c in m.tool_calls
            ],
        }
    return {"role": m.role, "content": m.content}


def _arguments(raw: str | None) -> dict[str, Any]:
    try:
        args = json.loads(raw or "{}")
    except json.JSONDecodeError:
        logger.warning("tool call arguments are not valid JSON: %.200s", raw)
        return {}
    return args if isinstance(args, dict) else {}
