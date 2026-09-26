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
