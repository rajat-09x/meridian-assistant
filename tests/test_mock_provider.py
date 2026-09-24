import pytest

from app.llm.base import LLMUnavailableError, Message
from app.llm.mock import MockLLMProvider
from app.schemas import Intent, TriageResult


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
