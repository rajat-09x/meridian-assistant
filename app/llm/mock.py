import asyncio
from collections import deque
from dataclasses import dataclass

from pydantic import BaseModel

from app.llm.base import LLMProvider, LLMResponse, Message, ToolSpec
from app.llm.output import CORRECTION_PREFIX
from app.schemas import Intent, TriageResult

# First match wins, so the more specific intents come first.
INTENT_KEYWORDS: list[tuple[Intent, tuple[str, ...]]] = [
    (
        Intent.ESCALATE_HUMAN,
        ("human", "agent", "representative", "speak to", "talk to", "complaint", "manager"),
    ),
    (
        Intent.DISPUTE_INITIATION,
        (
            "dispute",
            "unauthorized",
            "unauthorised",
            "didn't make",
            "did not make",
            "don't recognize",
            "fraud",
            "charged twice",
            "chargeback",
        ),
    ),
    (Intent.FEE_INQUIRY, ("fee", "overdraft", "charge", "cost")),
    (Intent.BALANCE_INQUIRY, ("balance", "how much money", "available funds")),
]

ACTIONS = {
    Intent.BALANCE_INQUIRY: "Look up the customer's accounts and share the available balances.",
    Intent.DISPUTE_INITIATION: "Confirm which transaction is disputed and open a dispute case.",
    Intent.FEE_INQUIRY: "Explain the relevant fee from the published fee schedule.",
    Intent.GENERAL_FAQ: "Answer from the help-center FAQ and offer further help.",
    Intent.ESCALATE_HUMAN: "Transfer the customer to a live agent with the conversation so far.",
}


@dataclass
class MockCall:
    messages: list[Message]
    tools: list[ToolSpec] | None
    output_schema: type[BaseModel] | None


class MockLLMProvider(LLMProvider):
    """Deterministic keyword-based model. Tests can queue canned replies with `script()`."""

    def __init__(self, latency: float = 0.0) -> None:
        self.latency = latency
        self.calls: list[MockCall] = []
        self._script: deque[str | LLMResponse | Exception] = deque()

    def script(self, *replies: str | LLMResponse | Exception) -> None:
        self._script.extend(replies)

    async def complete(
        self,
        messages: list[Message],
        *,
        tools: list[ToolSpec] | None = None,
        output_schema: type[BaseModel] | None = None,
    ) -> LLMResponse:
        self.calls.append(MockCall(list(messages), tools, output_schema))
        if self.latency:
            await asyncio.sleep(self.latency)
        if self._script:
            reply = self._script.popleft()
            if isinstance(reply, Exception):
                raise reply
            return reply if isinstance(reply, LLMResponse) else LLMResponse(content=reply)
        return LLMResponse(content=self._triage(messages).model_dump_json())

    def _triage(self, messages: list[Message]) -> TriageResult:
        text = _customer_text(messages).lower()
        for intent, keywords in INTENT_KEYWORDS:
            if any(k in text for k in keywords):
                return TriageResult(
                    intent=intent, confidence_score=0.9, suggested_action=ACTIONS[intent]
                )
        return TriageResult(
            intent=Intent.GENERAL_FAQ,
            confidence_score=0.6,
            suggested_action=ACTIONS[Intent.GENERAL_FAQ],
        )


def _customer_text(messages: list[Message]) -> str:
    """Latest user message, skipping our own correction prompts."""
    for m in reversed(messages):
        if m.role == "user" and not m.content.startswith(CORRECTION_PREFIX):
            return m.content
    return ""
