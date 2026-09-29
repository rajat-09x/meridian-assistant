"""Read-only lookups the triage model can call.

Tools always run for the customer on the request; the model never picks whose data it reads.
"""

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from app.customers.store import CustomerStore
from app.llm.base import ToolCall, ToolSpec

FEE_SCHEDULE = {
    "monthly_maintenance": "12.00 USD, waived with a 1,500 USD minimum daily balance",
    "overdraft": "35.00 USD per item, at most 3 per day",
    "out_of_network_atm": "3.00 USD per withdrawal",
    "domestic_wire": "25.00 USD",
    "international_wire": "45.00 USD",
    "foreign_transaction": "3% of the transaction amount",
}

NO_ARGS: dict[str, Any] = {"type": "object", "properties": {}}
logger = logging.getLogger(__name__)

# Audited independent reads. New tools are sequential unless explicitly reviewed here.
PARALLEL_READS = frozenset({"get_account_balance", "get_recent_transactions", "get_fee_schedule"})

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


class BankTools:
    specs = TOOLS

    def __init__(self, customers: CustomerStore) -> None:
        self._customers = customers
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="bank-tool")
        self._slots = asyncio.Semaphore(4)

    async def run_many(self, calls: list[ToolCall], customer_id: str) -> list[dict[str, Any]]:
        """Run adjacent independent reads together; other tools form ordering barriers.

        Results retain request order, even when calls finish out of order. SQLite still
        serializes access to its shared connection; offloading keeps waits off the event loop.
        """
        results: list[dict[str, Any]] = []
        pending: list[ToolCall] = []
        for call in calls:
            if call.name in PARALLEL_READS:
                pending.append(call)
                continue
            if pending:
                results.extend(
                    await asyncio.gather(*(self._execute(c, customer_id) for c in pending))
                )
                pending.clear()
            results.append(await self._execute(call, customer_id))
        if pending:
            results.extend(await asyncio.gather(*(self._execute(c, customer_id) for c in pending)))
        return results

    async def _execute(self, call: ToolCall, customer_id: str) -> dict[str, Any]:
        async with self._slots:
            try:
                return await asyncio.get_running_loop().run_in_executor(
                    self._executor, self.run, call, customer_id
                )
            except Exception:
                logger.exception("bank tool %s failed", call.name)
                return {"error": f"{call.name} is temporarily unavailable"}

    async def aclose(self) -> None:
        # Cancelling an await cannot stop a running sync function. Drain those functions
        # before the application closes their shared database connection.
        await asyncio.to_thread(self._executor.shutdown, wait=True, cancel_futures=True)

    def run(self, call: ToolCall, customer_id: str) -> dict[str, Any]:
        match call.name:
            case "get_account_balance":
                accounts = self._customers.accounts(customer_id)
                if not accounts:
                    return {"error": "no accounts found for this customer"}
                return {
                    "currency": "USD",
                    "accounts": [
                        {
                            "account_id": a.account_id,
                            "type": a.type,
                            "available_balance": str(a.balance),
                        }
                        for a in accounts
                    ],
                }
            case "get_recent_transactions":
                limit = _limit(call.arguments.get("limit"))
                return {
                    "transactions": [
                        {
                            "transaction_id": t.transaction_id,
                            "date": t.created_at.date().isoformat(),
                            "merchant": t.merchant,
                            "amount": str(t.amount),
                        }
                        for t in self._customers.transactions(customer_id, limit)
                    ]
                }
            case "get_fee_schedule":
                return {"fees": FEE_SCHEDULE}
        return {"error": f"unknown tool {call.name!r}"}


def _limit(value: Any, default: int = 5) -> int:
    try:
        return max(1, min(10, int(value)))
    except (TypeError, ValueError):
        return default
