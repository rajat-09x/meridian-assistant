import asyncio
import json
import random
from collections import deque
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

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
)
from app.llm.output import CORRECTION_PREFIX
from app.schemas import DisputeCategory, DisputeEnrichment, Intent, RiskLevel, TriageResult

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

TOOL_FOR_INTENT: dict[Intent, tuple[str, dict[str, Any]]] = {
    Intent.BALANCE_INQUIRY: ("get_account_balance", {}),
    Intent.DISPUTE_INITIATION: ("get_recent_transactions", {"limit": 3}),
    Intent.FEE_INQUIRY: ("get_fee_schedule", {}),
}

FEE_KEYWORDS = {
    "overdraft": "overdraft",
    "atm": "out_of_network_atm",
    "international": "international_wire",
    "wire": "domestic_wire",
    "foreign": "foreign_transaction",
    "maintenance": "monthly_maintenance",
    "monthly": "monthly_maintenance",
}

CATEGORY_KEYWORDS: list[tuple[DisputeCategory, tuple[str, ...]]] = [
    (
        DisputeCategory.UNAUTHORIZED_CHARGE,
        ("unauthori", "didn't make", "did not make", "don't recognize", "fraud", "stolen"),
    ),
    (
        DisputeCategory.BILLING_ERROR,
        ("twice", "double", "duplicate", "wrong amount", "overcharged", "after cancel"),
    ),
    (
        DisputeCategory.MERCHANT_DISPUTE,
        ("never arrived", "never received", "not received", "defective", "not as described"),
    ),
]

CATEGORY_LABELS = {
    DisputeCategory.UNAUTHORIZED_CHARGE: "Unauthorized charge",
    DisputeCategory.BILLING_ERROR: "Billing error",
    DisputeCategory.MERCHANT_DISPUTE: "Merchant dispute",
    DisputeCategory.OTHER: "Dispute",
}


@dataclass
class MockCall:
    messages: list[Message]
    tools: list[ToolSpec] | None
    tool_choice: ToolChoice
    output_schema: type[BaseModel] | None


class MockLLMProvider(LLMProvider):
    """Deterministic keyword-based model. Tests can queue canned replies with `script()`.

    `failure_rate` makes dispute enrichment calls fail at random (half timeouts, half
    upstream errors) to exercise the worker retries. Pass `seed` for a repeatable run.
    """

    def __init__(
        self, latency: float = 0.0, failure_rate: float = 0.0, seed: int | None = None
    ) -> None:
        self.latency = latency
        self.failure_rate = failure_rate
        self.calls: list[MockCall] = []
        self._script: deque[str | LLMResponse | Exception] = deque()
        self._rng = random.Random(seed)

    def script(self, *replies: str | LLMResponse | Exception) -> None:
        self._script.extend(replies)

    async def complete(
        self,
        messages: list[Message],
        *,
        tools: list[ToolSpec] | None = None,
        tool_choice: ToolChoice = "auto",
        output_schema: type[BaseModel] | None = None,
    ) -> LLMResponse:
        self.calls.append(MockCall(list(messages), tools, tool_choice, output_schema))
        if self.latency:
            await asyncio.sleep(self.latency)
        if self._script:
            reply = self._script.popleft()
            if isinstance(reply, Exception):
                raise reply
            return reply if isinstance(reply, LLMResponse) else LLMResponse(content=reply)
        if output_schema is DisputeEnrichment:
            self._maybe_fail()
            return LLMResponse(content=_enrich(messages).model_dump_json())
        return self._triage(messages, tools if tool_choice == "auto" else None)

    def _maybe_fail(self) -> None:
        if self._rng.random() >= self.failure_rate:
            return
        if self._rng.random() < 0.5:
            raise LLMTimeoutError("simulated timeout")
        raise LLMUnavailableError("simulated upstream 503")

    def _triage(self, messages: list[Message], tools: list[ToolSpec] | None) -> LLMResponse:
        text = _customer_text(messages).lower()
        intent, confidence = _classify(text)
        results = _tool_results(messages)

        wanted = TOOL_FOR_INTENT.get(intent)
        if wanted and not results and any(t.name == wanted[0] for t in tools or []):
            name, args = wanted
            return LLMResponse(tool_calls=[ToolCall(f"call_{len(self.calls)}", name, args)])

        result = TriageResult(
            intent=intent,
            confidence_score=confidence,
            suggested_action=_action(intent, text, results[0] if results else {}),
        )
        return LLMResponse(content=result.model_dump_json())


def _classify(text: str) -> tuple[Intent, float]:
    for intent, keywords in INTENT_KEYWORDS:
        if any(k in text for k in keywords):
            return intent, 0.9
    return Intent.GENERAL_FAQ, 0.6


def _action(intent: Intent, text: str, data: dict[str, Any]) -> str:
    if intent is Intent.BALANCE_INQUIRY and "error" in data:
        return "No accounts were found for this customer, so offer to open one."
    if intent is Intent.DISPUTE_INITIATION and data.get("transactions") == []:
        return "No recent card transactions were found, so ask for the transaction details."
    if intent is Intent.BALANCE_INQUIRY and "accounts" in data:
        balances = ", ".join(f"{a['type']} {a['available_balance']} USD" for a in data["accounts"])
        return f"Tell the customer their available balances: {balances}."
    if intent is Intent.DISPUTE_INITIATION and data.get("transactions"):
        t = data["transactions"][0]
        return (
            f"Ask which transaction to dispute (latest: {t['merchant']} {t['amount']} USD "
            f"on {t['date']}, {t['transaction_id']}) and open a dispute case."
        )
    if intent is Intent.FEE_INQUIRY and "fees" in data:
        fee = next((key for word, key in FEE_KEYWORDS.items() if word in text), None)
        if fee:
            return f"Explain the {fee.replace('_', ' ')} fee: {data['fees'][fee]}."
    return ACTIONS[intent]


def _enrich(messages: list[Message]) -> DisputeEnrichment:
    dispute = json.loads(_customer_text(messages))
    reason = " ".join(dispute["dispute_reason"].split())
    amount = Decimal(dispute["amount_usd"])

    category = next(
        (c for c, words in CATEGORY_KEYWORDS if any(w in reason.lower() for w in words)),
        DisputeCategory.OTHER,
    )
    if category is DisputeCategory.UNAUTHORIZED_CHARGE or amount > 1000:
        risk = RiskLevel.HIGH
    elif amount >= 200:
        risk = RiskLevel.MEDIUM
    else:
        risk = RiskLevel.LOW

    if len(reason) > 80:
        reason = reason[:77] + "..."
    summary = f"{CATEGORY_LABELS[category]} on {dispute['transaction_id']} ({amount} USD): {reason}"
    return DisputeEnrichment(risk_level=risk, dispute_category=category, summary=summary)


def _customer_text(messages: list[Message]) -> str:
    """Latest user message, skipping our own correction prompts."""
    for m in reversed(messages):
        if m.role == "user" and not m.content.startswith(CORRECTION_PREFIX):
            return m.content
    return ""


def _tool_results(messages: list[Message]) -> list[dict[str, Any]]:
    """Tool outputs received since the latest customer message, newest first."""
    results = []
    for m in reversed(messages):
        if m.role == "tool":
            results.append(json.loads(m.content))
        elif m.role == "user" and not m.content.startswith(CORRECTION_PREFIX):
            break
    return results
