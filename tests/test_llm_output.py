import pytest

from app.llm.base import InvalidOutputError
from app.llm.output import parse_output
from app.schemas import Intent, TriageResult

VALID = '{"intent": "FEE_INQUIRY", "confidence_score": 0.8, "suggested_action": "Explain it."}'


def test_parses_plain_json():
    result = parse_output(VALID, TriageResult)
    assert result.intent is Intent.FEE_INQUIRY
    assert result.confidence_score == 0.8


def test_tolerates_code_fence_and_prose():
    result = parse_output(f"Sure, here you go:\n```json\n{VALID}\n```", TriageResult)
    assert result.intent is Intent.FEE_INQUIRY


def test_normalizes_intent_and_action():
    raw = (
        '{"intent": " balance_inquiry ", "confidence_score": 1, '
        '"suggested_action": "Share the\\n balance."}'
    )
    result = parse_output(raw, TriageResult)
    assert result.intent is Intent.BALANCE_INQUIRY
    assert result.suggested_action == "Share the balance."


@pytest.mark.parametrize(
    ("raw", "error"),
    [
        ("It's probably a fee question.", "JSON object"),
        ('{"intent": "FEE_INQUIRY", "confidence_score": 0.8', "JSON object"),
        ("{intent: FEE_INQUIRY}", "Invalid JSON"),
        ('{"intent": "LOAN", "confidence_score": 0.8, "suggested_action": "x"}', "intent"),
        (
            '{"intent": "FEE_INQUIRY", "confidence_score": 1.5, "suggested_action": "x"}',
            "confidence_score",
        ),
        ('{"intent": "FEE_INQUIRY", "confidence_score": 0.5}', "suggested_action"),
    ],
)
def test_rejects_invalid_output(raw, error):
    with pytest.raises(InvalidOutputError, match=error):
        parse_output(raw, TriageResult)
