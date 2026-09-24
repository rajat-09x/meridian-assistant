import json

import anthropic
import httpx2
import pytest

from app.chat.tools import TOOLS
from app.config import Settings
from app.llm import create_provider
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.base import (
    LLMRequestError,
    LLMTimeoutError,
    LLMUnavailableError,
    Message,
    ToolCall,
)
from app.schemas import TriageResult

ANSWER = '{"intent": "BALANCE_INQUIRY", "confidence_score": 0.9, "suggested_action": "Share it."}'
THINKING = {"type": "thinking", "thinking": "", "signature": "sig-abc"}


def message(*content: dict, stop_reason: str = "end_turn", **extra) -> dict:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5",
        "content": list(content),
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 5},
        **extra,
    }


def text(value: str) -> dict:
    return {"type": "text", "text": value}


class FakeServer:
    def __init__(self, *replies: dict | httpx2.Response | Exception) -> None:
        self.requests: list[httpx2.Request] = []
        self._replies = list(replies)

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, httpx2.Response) else httpx2.Response(200, json=reply)

    def body(self, i: int = 0) -> dict:
        return json.loads(self.requests[i].content)


@pytest.fixture
async def make_provider():
    providers: list[AnthropicProvider] = []

    def make(server: FakeServer, model: str = "claude-opus-5", **kwargs) -> AnthropicProvider:
        client = httpx2.AsyncClient(transport=httpx2.MockTransport(server))
        provider = AnthropicProvider(model, api_key="test", http_client=client, **kwargs)
        providers.append(provider)
        return provider

    yield make
    for provider in providers:
        await provider.aclose()


async def test_builds_messages_api_request(make_provider):
    server = FakeServer(message(text(ANSWER)))
    messages = [
        Message.system("You are a bank assistant."),
        Message.user("balance and fees?"),
        Message.assistant(
            tool_calls=[
                ToolCall("t1", "get_account_balance", {}),
                ToolCall("t2", "get_fee_schedule", {}),
            ]
        ),
        Message.tool("t1", '{"accounts": []}'),
        Message.tool("t2", '{"fees": {}}'),
    ]

    reply = await make_provider(server).complete(messages, tools=TOOLS, output_schema=TriageResult)

    assert reply.content == ANSWER
    body = server.body()
    assert body["model"] == "claude-opus-5"
    assert body["system"] == "You are a bank assistant."
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    assert [b["id"] for b in body["messages"][1]["content"]] == ["t1", "t2"]
    assert [b["tool_use_id"] for b in body["messages"][2]["content"]] == ["t1", "t2"]
    assert [t["name"] for t in body["tools"]] == [t.name for t in TOOLS]
    assert body["tool_choice"] == {"type": "auto"}
    assert body["output_config"] == {
        "effort": "low",
        "format": {"type": "json_schema", "schema": anthropic.transform_schema(TriageResult)},
    }
    assert body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in server.requests[0].headers["anthropic-beta"]


async def test_replays_thinking_blocks_with_tool_results(make_provider):
    tool_use = {"type": "tool_use", "id": "toolu_1", "name": "get_account_balance", "input": {}}
    server = FakeServer(message(THINKING, tool_use, stop_reason="tool_use"), message(text(ANSWER)))
    provider = make_provider(server)
    history = [Message.user("What's my balance?")]

    first = await provider.complete(history, tools=TOOLS, output_schema=TriageResult)
    history += [
        Message.assistant(first.content, first.tool_calls, first.raw),
        Message.tool("toolu_1", '{"accounts": []}'),
    ]
    second = await provider.complete(
        history, tools=TOOLS, tool_choice="none", output_schema=TriageResult
    )

    assert first.tool_calls == [ToolCall("toolu_1", "get_account_balance", {})]
    assert second.content == ANSWER
    replayed = server.body(1)["messages"][1]["content"]
    assert replayed[0] == THINKING
    assert replayed[1]["id"] == "toolu_1"
    assert server.body(1)["tool_choice"] == {"type": "none"}


async def test_refusal_is_not_retryable(make_provider):
    refusal = message(stop_reason="refusal", stop_details={"type": "refusal", "category": "cyber"})
    provider = make_provider(FakeServer(refusal))

    with pytest.raises(LLMRequestError, match="declined") as exc_info:
        await provider.complete([Message.user("hi")])

    assert exc_info.value.retryable is False


async def test_other_models_skip_fallbacks_and_effort(make_provider):
    server = FakeServer(message(text("ok")))

    await make_provider(server, model="claude-haiku-4-5", effort=None).complete(
        [Message.user("hi")]
    )

    body = server.body()
    assert "fallbacks" not in body
    assert "output_config" not in body
    assert "anthropic-beta" not in server.requests[0].headers


def http_error(status: int, kind: str) -> httpx2.Response:
    return httpx2.Response(
        status, json={"type": "error", "error": {"type": kind, "message": f"status {status}"}}
    )


@pytest.mark.parametrize(
    ("reply", "error", "retryable"),
    [
        (http_error(529, "overloaded_error"), LLMUnavailableError, True),
        (http_error(429, "rate_limit_error"), LLMUnavailableError, True),
        (http_error(500, "api_error"), LLMUnavailableError, True),
        (http_error(401, "authentication_error"), LLMRequestError, False),
        (http_error(400, "invalid_request_error"), LLMRequestError, False),
        (httpx2.ReadTimeout("too slow"), LLMTimeoutError, True),
        (httpx2.ConnectError("connection refused"), LLMUnavailableError, True),
    ],
)
async def test_maps_sdk_errors(make_provider, reply, error, retryable):
    provider = make_provider(FakeServer(reply))

    with pytest.raises(error) as exc_info:
        await provider.complete([Message.user("hi")])

    assert exc_info.value.retryable is retryable


def test_factory_builds_anthropic_provider():
    settings = Settings(_env_file=None, llm_provider="anthropic", anthropic_api_key="test")

    assert isinstance(create_provider(settings), AnthropicProvider)
