"""Read-only lookups the triage model can call, backed by seeded demo data.

Tools always run for the customer on the request; the model never picks whose data it reads.
"""

from typing import Any

from app.llm.base import ToolCall, ToolSpec

ACCOUNTS: dict[str, list[dict[str, str]]] = {
    "cust_001": [
        {"account_id": "chk_1001", "type": "checking", "available_balance": "2450.10"},
        {"account_id": "sav_1002", "type": "savings", "available_balance": "10200.00"},
    ],
    "cust_002": [
        {"account_id": "chk_2001", "type": "checking", "available_balance": "86.42"},
    ],
}


def _txn(transaction_id: str, date: str, merchant: str, amount: str) -> dict[str, str]:
    return {"transaction_id": transaction_id, "date": date, "merchant": merchant, "amount": amount}


TRANSACTIONS: dict[str, list[dict[str, str]]] = {
    "cust_001": [
        _txn("txn_9001", "2026-09-21", "Amazon", "129.99"),
        _txn("txn_9002", "2026-09-21", "Amazon", "129.99"),
        _txn("txn_9003", "2026-09-19", "Shell", "54.20"),
        _txn("txn_9004", "2026-09-17", "Netflix", "15.49"),
    ],
    "cust_002": [
        _txn("txn_9101", "2026-09-20", "Uber", "23.10"),
    ],
}

FEE_SCHEDULE = {
    "monthly_maintenance": "12.00 USD, waived with a 1,500 USD minimum daily balance",
    "overdraft": "35.00 USD per item, at most 3 per day",
    "out_of_network_atm": "3.00 USD per withdrawal",
    "domestic_wire": "25.00 USD",
    "international_wire": "45.00 USD",
    "foreign_transaction": "3% of the transaction amount",
}

NO_ARGS: dict[str, Any] = {"type": "object", "properties": {}}

TOOLS = [
    ToolSpec(
        "get_account_balance",
        "Get the customer's accounts with their available balances in USD.",
        NO_ARGS,
    ),
    ToolSpec(
        "get_recent_transactions",
        "List the customer's most recent card transactions, newest first.",
        {
            "type": "object",
            "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 10}},
        },
    ),
    ToolSpec("get_fee_schedule", "Get Meridian Bank's standard fee schedule.", NO_ARGS),
]


def run_tool(call: ToolCall, customer_id: str) -> dict[str, Any]:
    match call.name:
        case "get_account_balance":
            accounts = ACCOUNTS.get(customer_id)
            if not accounts:
                return {"error": "no accounts found for this customer"}
            return {"currency": "USD", "accounts": accounts}
        case "get_recent_transactions":
            limit = _limit(call.arguments.get("limit"))
            return {"transactions": TRANSACTIONS.get(customer_id, [])[:limit]}
        case "get_fee_schedule":
            return {"fees": FEE_SCHEDULE}
    return {"error": f"unknown tool {call.name!r}"}


def _limit(value: Any, default: int = 5) -> int:
    try:
        return max(1, min(10, int(value)))
    except (TypeError, ValueError):
        return default
