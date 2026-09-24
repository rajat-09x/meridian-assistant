import json

import pytest

from app.llm.base import LLMError, LLMUnavailableError, Message
from app.llm.mock import MockLLMProvider
from app.schemas import DisputeEnrichment, Intent, TriageResult


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("What's my checking balance?", Intent.BALANCE_INQUIRY),
        ("Why was I charged an overdraft fee?", Intent.FEE_INQUIRY),
        ("I don't recognize this payment and want to dispute it", Intent.DISPUTE_INITIATION),
        ("Let me speak to a human please", Intent.ESCALATE_HUMAN),
        ("What are your branch opening hours?", Intent.GENERAL_FAQ),
    ],
)
async def test_classifies_by_keywords(text, intent):
    reply = await MockLLMProvider().complete([Message.user(text)])
    assert TriageResult.model_validate_json(reply.content).intent is intent


async def test_scripted_replies_are_used_first():
    llm = MockLLMProvider()
    llm.script("not json", LLMUnavailableError("down"))

    assert (await llm.complete([Message.user("balance?")])).content == "not json"
    with pytest.raises(LLMUnavailableError):
        await llm.complete([Message.user("balance?")])
    reply = await llm.complete([Message.user("balance?")])

    assert TriageResult.model_validate_json(reply.content).intent is Intent.BALANCE_INQUIRY
    assert len(llm.calls) == 3


async def enrich(llm, reason, amount="50.00"):
    dispute = {"transaction_id": "txn_1", "amount_usd": amount, "dispute_reason": reason}
    reply = await llm.complete([Message.user(json.dumps(dispute))], output_schema=DisputeEnrichment)
    return DisputeEnrichment.model_validate_json(reply.content)


@pytest.mark.parametrize(
    ("reason", "amount", "category", "risk"),
    [
        ("I didn't make this purchase", "20.00", "UNAUTHORIZED_CHARGE", "HIGH"),
        ("Charged twice for one order", "250.00", "BILLING_ERROR", "MEDIUM"),
        ("The package never arrived", "80.00", "MERCHANT_DISPUTE", "LOW"),
        ("Something is off with this one", "1500.00", "OTHER", "HIGH"),
    ],
)
async def test_enrichment_rules(reason, amount, category, risk):
    result = await enrich(MockLLMProvider(), reason, amount)

    assert result.dispute_category == category
    assert result.risk_level == risk


async def test_failure_rate_is_roughly_honoured():
    llm = MockLLMProvider(failure_rate=0.2, seed=7)
    failures = 0
    for _ in range(1000):
        try:
            await enrich(llm, "Charged twice")
        except LLMError:
            failures += 1

    assert 150 <= failures <= 250
