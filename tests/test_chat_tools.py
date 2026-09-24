from app.chat.tools import run_tool
from app.llm.base import LLMResponse, ToolCall


def test_balance_question_calls_balance_tool(chat, llm):
    body = chat("What's my balance?").json()

    assert body["intent"] == "BALANCE_INQUIRY"
    assert body["tools_used"] == ["get_account_balance"]
    assert "2450.10" in body["suggested_action"]
    followup = llm.calls[1].messages
    assert [m.role for m in followup[-2:]] == ["assistant", "tool"]
    assert followup[-1].tool_call_id == followup[-2].tool_calls[0].id


def test_tools_read_the_requesting_customers_data(chat):
    body = chat("What's my balance?", customer="cust_002").json()

    assert "86.42" in body["suggested_action"]
    assert "2450.10" not in body["suggested_action"]


def test_dispute_looks_up_recent_transactions(chat):
    body = chat("I want to dispute a card payment").json()

    assert body["intent"] == "DISPUTE_INITIATION"
    assert body["tools_used"] == ["get_recent_transactions"]
    assert "txn_9001" in body["suggested_action"]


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


def test_model_cannot_choose_the_customer():
    call = ToolCall("c1", "get_account_balance", {"customer_id": "cust_002"})

    result = run_tool(call, customer_id="cust_001")

    assert [a["account_id"] for a in result["accounts"]] == ["chk_1001", "sav_1002"]


def test_bad_tool_calls_return_errors_not_exceptions():
    assert "error" in run_tool(ToolCall("c1", "get_account_balance", {}), "cust_unknown")
    assert "error" in run_tool(ToolCall("c1", "transfer_funds", {"amount": 500}), "cust_001")
    txns = run_tool(ToolCall("c1", "get_recent_transactions", {"limit": "lots"}), "cust_001")
    assert len(txns["transactions"]) == 4
