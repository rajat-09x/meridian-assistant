import json

import httpx2
import pytest

from app.chat.tools import TOOLS
from app.config import Settings
from app.llm import create_provider
from app.llm.base import (
    LLMRequestError,
    LLMTimeoutError,
    LLMUnavailableError,
    Message,
    RealLLMProvider,
    ToolCall,
)
from app.llm.openai_provider import OpenAIProvider
from app.schemas import TriageResult

ANSWER = '{"intent": "FEE_INQUIRY", "confidence_score": 0.8, "suggested_action": "Explain it."}'


def completion(content: str | None = None, tool_calls: list[dict] | None = None) -> dict:
    message = {"role": "assistant", "content": content, "tool_calls": tool_calls}
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 0,
        "model": "test-model",
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
    }


class FakeServer:
    def __init__(self, *replies: dict | httpx2.Response | Exception) -> None:
        self.requests: list[dict] = []
        self._replies = list(replies)

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, httpx2.Response) else httpx2.Response(200, json=reply)


@pytest.fixture
async def make_provider():
    providers: list[OpenAIProvider] = []

    def make(server: FakeServer, **kwargs) -> OpenAIProvider:
        client = httpx2.AsyncClient(transport=httpx2.MockTransport(server))
        provider = OpenAIProvider("test-model", api_key="test", http_client=client, **kwargs)
        providers.append(provider)
        return provider

    yield make
    for provider in providers:
        await provider.aclose()


async def test_sends_conversation_and_parses_tool_calls(make_provider):
    tool_call = {
        "id": "call_2",
        "type": "function",
        "function": {"name": "get_recent_transactions", "arguments": '{"limit": 3}'},
    }
    server = FakeServer(completion(tool_calls=[tool_call]))
    messages = [
        Message.system("You are a bank assistant."),
        Message.user("balance?"),
        Message.assistant(tool_calls=[ToolCall("call_1", "get_account_balance", {})]),
        Message.tool("call_1", '{"accounts": []}'),
    ]

    reply = await make_provider(server).complete(messages, tools=TOOLS, output_schema=TriageResult)

    assert reply.tool_calls == [ToolCall("call_2", "get_recent_transactions", {"limit": 3})]
    body = server.requests[0]
    assert body["model"] == "test-model"
    assert [m["role"] for m in body["messages"]] == ["system", "user", "assistant", "tool"]
    assert body["messages"][2]["tool_calls"][0]["function"] == {
        "name": "get_account_balance",
        "arguments": "{}",
    }
    assert body["messages"][3]["tool_call_id"] == "call_1"
    assert [t["function"]["name"] for t in body["tools"]] == [t.name for t in TOOLS]
    assert body["tool_choice"] == "auto"
    assert "response_format" not in body
    assert "temperature" not in body


async def test_asks_for_json_when_an_answer_is_expected(make_provider):
    server = FakeServer(completion(ANSWER), completion(ANSWER))
    provider = make_provider(server, temperature=0)

    reply = await provider.complete([Message.user("fees?")], output_schema=TriageResult)
    await provider.complete(
        [Message.user("fees?")], tools=TOOLS, tool_choice="none", output_schema=TriageResult
    )

    assert reply.content == ANSWER
    assert reply.tool_calls == []
    for body in server.requests:
        assert body["response_format"]["type"] == "json_schema"
        assert body["response_format"]["json_schema"]["name"] == "TriageResult"
        assert body["temperature"] == 0
    assert server.requests[1]["tool_choice"] == "none"


async def test_unparseable_tool_arguments_become_empty(make_provider):
    tool_call = {
        "id": "call_1",
        "type": "function",
        "function": {"name": "get_fee_schedule", "arguments": "{not json"},
    }
    server = FakeServer(completion(tool_calls=[tool_call]))

    reply = await make_provider(server).complete([Message.user("fees?")], tools=TOOLS)

    assert reply.tool_calls == [ToolCall("call_1", "get_fee_schedule", {})]


def http_error(status: int) -> httpx2.Response:
    return httpx2.Response(status, json={"error": {"message": f"status {status}"}})


@pytest.mark.parametrize(
    ("reply", "error", "retryable"),
    [
        (http_error(429), LLMUnavailableError, True),
        (http_error(503), LLMUnavailableError, True),
        (http_error(401), LLMRequestError, False),
        (http_error(400), LLMRequestError, False),
        (httpx2.ReadTimeout("too slow"), LLMTimeoutError, True),
        (httpx2.ConnectError("connection refused"), LLMUnavailableError, True),
    ],
)
async def test_maps_sdk_errors(make_provider, reply, error, retryable):
    provider = make_provider(FakeServer(reply))

    with pytest.raises(error) as exc_info:
        await provider.complete([Message.user("hi")])

    assert exc_info.value.retryable is retryable


def test_factory_points_ollama_at_localhost():
    llm = create_provider(Settings(_env_file=None, llm_provider="ollama"))

    assert isinstance(llm, OpenAIProvider)
    assert isinstance(llm, RealLLMProvider)
    assert str(llm._client.base_url).startswith("http://localhost:11434/v1")
