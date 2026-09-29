import time

import pytest
from fastapi.testclient import TestClient

from app.llm.base import LLMRequestError, LLMUnavailableError
from app.llm.mock import MockLLMProvider
from app.main import create_app


def test_classifies_message(chat):
    resp = chat("What's my checking balance?")

    assert resp.status_code == 200
    body = resp.json()
    assert body["session_id"] == "sess_1"
    assert body["intent"] == "BALANCE_INQUIRY"
    assert 0.5 < body["confidence_score"] <= 1.0
    assert body["suggested_action"]
    assert body["fallback"] is False


@pytest.mark.parametrize(
    "payload",
    [
        {"customer_id": "cust_001", "session_id": "s1", "message": "   "},
        {"customer_id": "cust_001", "message": "hello"},
        {"customer_id": "not valid!", "session_id": "s1", "message": "hello"},
        {"customer_id": "cust_001", "session_id": "s1", "message": "x" * 2001},
    ],
)
def test_rejects_invalid_requests(client, payload):
    assert client.post("/assistant/chat", json=payload).status_code == 422


def test_malformed_output_is_retried_with_correction(chat, llm):
    llm.script("Sure! This looks like a balance question.")

    body = chat("What's my checking balance?").json()

    assert body["intent"] == "BALANCE_INQUIRY"
    assert body["fallback"] is False
    assert len(llm.calls) == 2
    retry = llm.calls[1].messages
    assert retry[-2].content == "Sure! This looks like a balance question."
    assert retry[-1].role == "user"
    assert "rejected" in retry[-1].content


def test_falls_back_when_retry_is_also_invalid(chat, llm):
    llm.script("not json", '{"intent": "LOANS", "confidence_score": 2}')

    resp = chat("What's my checking balance?")

    assert resp.status_code == 200
    body = resp.json()
    assert body["intent"] == "GENERAL_FAQ"
    assert body["confidence_score"] == 0.0
    assert body["fallback"] is True
    assert len(llm.calls) == 2


@pytest.mark.parametrize(
    "error", [LLMUnavailableError("503"), LLMRequestError("401"), RuntimeError("bug")]
)
def test_provider_errors_fall_back_instead_of_500(chat, llm, error):
    llm.script(error)

    resp = chat("What's my checking balance?")

    assert resp.status_code == 200
    assert resp.json()["fallback"] is True
    assert len(llm.calls) == 1


def test_slow_model_falls_back_within_timeout(settings):
    settings = settings.model_copy(update={"chat_timeout_seconds": 0.1})
    app = create_app(settings, llm=MockLLMProvider(latency=30))
    payload = {"customer_id": "cust_001", "session_id": "s1", "message": "balance?"}

    with TestClient(app) as client:
        started = time.perf_counter()
        resp = client.post("/assistant/chat", json=payload)
        elapsed = time.perf_counter() - started

    assert resp.status_code == 200
    assert resp.json()["fallback"] is True
    # Nowhere near the model's 30 s, with room for a slow CI runner.
    assert elapsed < 5


def test_session_history_is_sent_to_model(chat, llm):
    chat("Hi, what are your opening hours?", session="sess_h")
    first_call_of_turn_two = len(llm.calls)
    chat("And on weekends?", session="sess_h")

    messages = llm.calls[first_call_of_turn_two].messages
    assert [m.role for m in messages] == ["system", "user", "assistant", "user"]
    assert messages[1].content == "Hi, what are your opening hours?"


def test_history_is_scoped_to_customer(chat, llm):
    chat("Hi, what are your opening hours?", session="shared", customer="cust_001")
    first_call_of_turn_two = len(llm.calls)
    chat("And on weekends?", session="shared", customer="cust_002")

    assert [m.role for m in llm.calls[first_call_of_turn_two].messages] == ["system", "user"]
