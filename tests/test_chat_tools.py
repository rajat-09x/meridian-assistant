import asyncio
import json
import threading
from decimal import Decimal

import pytest

from app.chat.tools import BankTools
from app.customers.store import CustomerStore
from app.db import Database
from app.llm.base import LLMResponse, ToolCall
from app.schemas import AccountType


@pytest.fixture
def bank(tmp_path):
    db = Database(str(tmp_path / "bank.db"))
    store = CustomerStore(db)
    yield store
    db.close()


def test_balance_question_calls_balance_tool(chat, llm, make_customer):
    customer_id = make_customer(balances=(2450.10, 10200))

    body = chat("What's my balance?", customer=customer_id).json()

    assert body["intent"] == "BALANCE_INQUIRY"
    assert body["tools_used"] == ["get_account_balance"]
    assert "2450.10" in body["suggested_action"]
    assert "10200.00" in body["suggested_action"]
    followup = llm.calls[1].messages
    assert [m.role for m in followup[-2:]] == ["assistant", "tool"]
    assert followup[-1].tool_call_id == followup[-2].tool_calls[0].id


def test_tools_read_the_requesting_customers_data(chat, make_customer):
    make_customer("Asha Rao", balances=(2450.10,))
    other = make_customer("Ben Ortiz", balances=(86.42,))

    body = chat("What's my balance?", customer=other).json()

    assert "86.42" in body["suggested_action"]
    assert "2450.10" not in body["suggested_action"]


def test_customer_without_accounts(chat):
    body = chat("What's my balance?", customer="cust_nobody").json()

    assert body["intent"] == "BALANCE_INQUIRY"
    assert body["fallback"] is False
    assert "No accounts" in body["suggested_action"]


def test_dispute_looks_up_recent_transactions(chat, client, make_customer):
    customer_id = make_customer(payments=[("Netflix", 15.49), ("Amazon", 129.99)])
    latest = client.get(f"/customers/{customer_id}/transactions").json()[0]

    body = chat("I want to dispute a card payment", customer=customer_id).json()

    assert body["intent"] == "DISPUTE_INITIATION"
    assert body["tools_used"] == ["get_recent_transactions"]
    assert latest["transaction_id"] in body["suggested_action"]
    assert "Amazon" in body["suggested_action"]


def test_fee_question_quotes_fee_schedule(chat):
    body = chat("How much is the overdraft fee?").json()

    assert body["tools_used"] == ["get_fee_schedule"]
    assert "35.00 USD" in body["suggested_action"]


def test_general_question_needs_no_tools(chat):
    body = chat("What are your opening hours?").json()

    assert body["intent"] == "GENERAL_FAQ"
    assert body["tools_used"] == []


def test_tool_loop_is_bounded(chat, llm):
    loop = LLMResponse(tool_calls=[ToolCall("c1", "get_fee_schedule", {})])
    llm.script(loop, loop, loop, loop)

    body = chat("Tell me about fees").json()

    assert body["fallback"] is False
    assert body["tools_used"] == ["get_fee_schedule"] * 3
    assert llm.calls[-1].tool_choice == "none"


def test_model_cannot_choose_the_customer(bank):
    asha = bank.create_customer("Asha Rao")
    ben = bank.create_customer("Ben Ortiz")
    mine = bank.open_account(asha.customer_id, AccountType.CHECKING, Decimal("10.00"))
    bank.open_account(ben.customer_id, AccountType.CHECKING, Decimal("99.00"))
    call = ToolCall("c1", "get_account_balance", {"customer_id": ben.customer_id})

    result = BankTools(bank).run(call, customer_id=asha.customer_id)

    assert [a["account_id"] for a in result["accounts"]] == [mine.account_id]


def test_bad_tool_calls_return_errors_not_exceptions(bank):
    tools = BankTools(bank)

    assert "error" in tools.run(ToolCall("c1", "get_account_balance", {}), "cust_unknown")
    assert "error" in tools.run(ToolCall("c1", "transfer_funds", {"amount": 500}), "cust_unknown")
    result = tools.run(ToolCall("c1", "get_recent_transactions", {"limit": "lots"}), "cust_x")
    assert result == {"transactions": []}


async def test_independent_tools_overlap_and_keep_result_order(bank, monkeypatch):
    tools = BankTools(bank)
    barrier = threading.Barrier(3, timeout=2)

    def read(call, customer_id):
        # Sequential execution would break the barrier and fail this test.
        barrier.wait()
        return {"tool": call.name, "customer": customer_id}

    monkeypatch.setattr(tools, "run", read)
    calls = [
        ToolCall("balance", "get_account_balance", {}),
        ToolCall("fees", "get_fee_schedule", {}),
        ToolCall("transactions", "get_recent_transactions", {}),
    ]
    try:
        results = await tools.run_many(calls, "customer_a")
        assert results == [{"tool": c.name, "customer": "customer_a"} for c in calls]
    finally:
        await tools.aclose()


async def test_unreviewed_tools_form_sequential_barriers(bank, monkeypatch):
    tools = BankTools(bank)
    events = []
    before = threading.Barrier(2, timeout=2)

    def run(call, customer_id):
        if call.id in {"a", "b"}:
            before.wait()
        events.append(call.id)
        return {"id": call.id}

    monkeypatch.setattr(tools, "run", run)
    calls = [
        ToolCall("a", "get_account_balance", {}),
        ToolCall("b", "get_fee_schedule", {}),
        ToolCall("barrier", "future_tool", {}),
        ToolCall("after", "get_recent_transactions", {}),
    ]
    try:
        results = await tools.run_many(calls, "c")
        assert set(events[:2]) == {"a", "b"}
        assert events[2:] == ["barrier", "after"]
        assert results == [{"id": c.id} for c in calls]
    finally:
        await tools.aclose()


async def test_tool_failure_does_not_discard_other_results(bank, monkeypatch):
    tools = BankTools(bank)
    original = tools.run

    def run(call, customer_id):
        if call.name == "get_account_balance":
            raise RuntimeError("private database details")
        return original(call, customer_id)

    monkeypatch.setattr(tools, "run", run)
    try:
        results = await tools.run_many(
            [ToolCall("a", "get_account_balance", {}), ToolCall("b", "get_fee_schedule", {})],
            "c",
        )
        assert results[0] == {"error": "get_account_balance is temporarily unavailable"}
        assert "fees" in results[1]
    finally:
        await tools.aclose()


def test_multiple_tool_results_keep_call_ids_in_model_history(chat, llm):
    calls = [
        ToolCall("balance_id", "get_account_balance", {}),
        ToolCall("fee_id", "get_fee_schedule", {}),
    ]
    llm.script(
        LLMResponse(tool_calls=calls),
        '{"intent":"FEE_INQUIRY","confidence_score":0.9,"suggested_action":"Explain fees."}',
    )
    body = chat("Balance and fees please").json()
    assert body["fallback"] is False
    assert body["tools_used"] == [c.name for c in calls]
    results = [m for m in llm.calls[1].messages if m.role == "tool"]
    assert [m.tool_call_id for m in results] == [c.id for c in calls]
    assert "fees" in json.loads(results[1].content)


async def test_tool_pool_has_four_thread_limit(bank, monkeypatch):
    tools = BankTools(bank)
    barrier = threading.Barrier(4, timeout=2)
    guard = threading.Lock()
    active = peak = 0

    def run(call, customer_id):
        nonlocal active, peak
        with guard:
            active += 1
            peak = max(peak, active)
        try:
            barrier.wait()
            return {"id": call.id}
        finally:
            with guard:
                active -= 1

    monkeypatch.setattr(tools, "run", run)
    try:
        results = await tools.run_many(
            [ToolCall(str(i), "get_fee_schedule", {}) for i in range(8)], "c"
        )
        assert results == [{"id": str(i)} for i in range(8)]
        assert peak == 4
    finally:
        await tools.aclose()


async def test_shutdown_drains_tools_after_request_cancellation(bank, monkeypatch):
    tools = BankTools(bank)
    started, release, finished = threading.Event(), threading.Event(), threading.Event()

    def run(call, customer_id):
        started.set()
        release.wait(timeout=2)
        finished.set()
        return {}

    monkeypatch.setattr(tools, "run", run)
    task = asyncio.create_task(tools.run_many([ToolCall("a", "get_fee_schedule", {})], "c"))
    try:
        assert await asyncio.to_thread(started.wait, 2)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        close = asyncio.create_task(tools.aclose())
        await asyncio.sleep(0)
        assert not close.done()
        release.set()
        await close
        assert finished.is_set()
    finally:
        release.set()
        await tools.aclose()
