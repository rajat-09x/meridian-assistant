import secrets
import sqlite3
import time
from datetime import UTC, datetime
from decimal import Decimal

from app.db import Database
from app.schemas import Account, AccountType, Customer, Transaction, TransactionCreate

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    customer_id TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    created_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS accounts (
    account_id    TEXT PRIMARY KEY,
    customer_id   TEXT NOT NULL REFERENCES customers (customer_id),
    type          TEXT NOT NULL,
    balance_cents INTEGER NOT NULL,
    created_at    REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS transactions (
    transaction_id TEXT PRIMARY KEY,
    account_id     TEXT NOT NULL REFERENCES accounts (account_id),
    customer_id    TEXT NOT NULL REFERENCES customers (customer_id),
    merchant       TEXT NOT NULL,
    amount_cents   INTEGER NOT NULL,
    created_at     REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_accounts_customer ON accounts (customer_id, created_at);
CREATE INDEX IF NOT EXISTS ix_transactions_customer ON transactions (customer_id, created_at);
"""


class CustomerStore:
    """Customers, their accounts and card transactions. Money is kept as integer cents."""

    def __init__(self, db: Database) -> None:
        self._db = db
        with db.lock:
            db.conn.executescript(SCHEMA)

    def create_customer(self, name: str) -> Customer:
        customer_id, now = _new_id("cust"), time.time()
        with self._db.lock:
            self._db.conn.execute(
                "INSERT INTO customers (customer_id, name, created_at) VALUES (?, ?, ?)",
                (customer_id, name, now),
            )
        return Customer(customer_id=customer_id, name=name, created_at=_ts(now))

    def list_customers(self) -> list[Customer]:
        with self._db.lock:
            customers = self._db.conn.execute(
                "SELECT * FROM customers ORDER BY created_at"
            ).fetchall()
            accounts = self._db.conn.execute(
                "SELECT * FROM accounts ORDER BY created_at"
            ).fetchall()
        by_customer: dict[str, list[Account]] = {}
        for row in accounts:
            by_customer.setdefault(row["customer_id"], []).append(_to_account(row))
        return [_to_customer(row, by_customer.get(row["customer_id"], [])) for row in customers]

    def get_customer(self, customer_id: str) -> Customer | None:
        with self._db.lock:
            row = self._db.conn.execute(
                "SELECT * FROM customers WHERE customer_id = ?", (customer_id,)
            ).fetchone()
        return _to_customer(row, self.accounts(customer_id)) if row else None

    def accounts(self, customer_id: str) -> list[Account]:
        with self._db.lock:
            rows = self._db.conn.execute(
                "SELECT * FROM accounts WHERE customer_id = ? ORDER BY created_at", (customer_id,)
            ).fetchall()
        return [_to_account(r) for r in rows]

    def open_account(
        self, customer_id: str, type: AccountType, opening_balance: Decimal
    ) -> Account | None:
        """Returns None if the customer doesn't exist."""
        account_id, now = _new_id("acc"), time.time()
        try:
            with self._db.lock:
                self._db.conn.execute(
                    """
                    INSERT INTO accounts (account_id, customer_id, type, balance_cents, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (account_id, customer_id, type, _to_cents(opening_balance), now),
                )
        except sqlite3.IntegrityError:
            return None
        return Account(
            account_id=account_id, type=type, balance=opening_balance, created_at=_ts(now)
        )

    def post_transaction(self, customer_id: str, data: TransactionCreate) -> Transaction | None:
        """Record a card payment and debit the account, atomically.

        Returns None if the account doesn't belong to this customer.
        """
        transaction_id, now, cents = _new_id("txn"), time.time(), _to_cents(data.amount)
        with self._db.transaction() as conn:
            debited = conn.execute(
                """
                UPDATE accounts SET balance_cents = balance_cents - ?
                WHERE account_id = ? AND customer_id = ?
                """,
                (cents, data.account_id, customer_id),
            ).rowcount
            if not debited:
                return None
            conn.execute(
                """
                INSERT INTO transactions (transaction_id, account_id, customer_id, merchant,
                                          amount_cents, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (transaction_id, data.account_id, customer_id, data.merchant, cents, now),
            )
        return Transaction(
            transaction_id=transaction_id,
            account_id=data.account_id,
            merchant=data.merchant,
            amount=data.amount,
            created_at=_ts(now),
        )

    def transactions(self, customer_id: str, limit: int = 20) -> list[Transaction]:
        """Newest first."""
        with self._db.lock:
            rows = self._db.conn.execute(
                """
                SELECT * FROM transactions WHERE customer_id = ?
                ORDER BY created_at DESC, rowid DESC LIMIT ?
                """,
                (customer_id, limit),
            ).fetchall()
        return [
            Transaction(
                transaction_id=r["transaction_id"],
                account_id=r["account_id"],
                merchant=r["merchant"],
                amount=_from_cents(r["amount_cents"]),
                created_at=_ts(r["created_at"]),
            )
            for r in rows
        ]


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(4)}"


def _to_cents(amount: Decimal) -> int:
    return int(amount * 100)


def _from_cents(cents: int) -> Decimal:
    return (Decimal(cents) / 100).quantize(Decimal("0.01"))


def _ts(value: float) -> datetime:
    return datetime.fromtimestamp(value, UTC)


def _to_account(row: sqlite3.Row) -> Account:
    return Account(
        account_id=row["account_id"],
        type=AccountType(row["type"]),
        balance=_from_cents(row["balance_cents"]),
        created_at=_ts(row["created_at"]),
    )


def _to_customer(row: sqlite3.Row, accounts: list[Account]) -> Customer:
    return Customer(
        customer_id=row["customer_id"],
        name=row["name"],
        created_at=_ts(row["created_at"]),
        accounts=accounts,
    )
