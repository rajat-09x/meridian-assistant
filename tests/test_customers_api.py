from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

from app.customers.store import CustomerStore
from app.db import Database
from app.schemas import AccountType, TransactionCreate


def new_customer(client, name="Asha Rao") -> str:
    return client.post("/customers", json={"name": name}).json()["customer_id"]


def new_account(client, customer_id, balance=1000, type="checking") -> str:
    resp = client.post(
        f"/customers/{customer_id}/accounts", json={"type": type, "opening_balance": balance}
    )
    return resp.json()["account_id"]


def test_create_and_get_customer(client):
    resp = client.post("/customers", json={"name": "  Asha Rao "})

    assert resp.status_code == 201
    customer = resp.json()
    assert customer["customer_id"].startswith("cust_")
    assert customer["name"] == "Asha Rao"
    assert customer["accounts"] == []
    assert client.get(f"/customers/{customer['customer_id']}").json() == customer


def test_open_account(client):
    customer_id = new_customer(client)

    resp = client.post(
        f"/customers/{customer_id}/accounts", json={"type": "savings", "opening_balance": 2500}
    )

    assert resp.status_code == 201
    account = resp.json()
    assert account["account_id"].startswith("acc_")
    assert account["type"] == "savings"
    assert account["balance"] == "2500.00"
    assert client.get(f"/customers/{customer_id}").json()["accounts"] == [account]


def test_transaction_debits_the_account(client):
    customer_id = new_customer(client)
    account_id = new_account(client, customer_id, balance=1000)

    first = client.post(
        f"/customers/{customer_id}/transactions",
        json={"account_id": account_id, "merchant": "Amazon", "amount": 129.99},
    )
    client.post(
        f"/customers/{customer_id}/transactions",
        json={"account_id": account_id, "merchant": "Shell", "amount": 54.2},
    )

    assert first.status_code == 201
    assert first.json()["transaction_id"].startswith("txn_")
    assert first.json()["amount"] == "129.99"
    balance = client.get(f"/customers/{customer_id}").json()["accounts"][0]["balance"]
    assert balance == "815.81"
    history = client.get(f"/customers/{customer_id}/transactions").json()
    assert [t["merchant"] for t in history] == ["Shell", "Amazon"]


def test_list_customers(client):
    first = new_customer(client, "Asha Rao")
    second = new_customer(client, "Ben Ortiz")
    new_account(client, second)

    customers = client.get("/customers").json()

    assert [c["customer_id"] for c in customers] == [first, second]
    assert [len(c["accounts"]) for c in customers] == [0, 1]


def test_unknown_customer_or_account(client):
    owner = new_customer(client)
    other = new_customer(client, "Ben Ortiz")
    account_id = new_account(client, owner)

    assert client.get("/customers/cust_missing").status_code == 404
    assert client.get("/customers/cust_missing/transactions").status_code == 404
    assert client.post("/customers/cust_missing/accounts", json={}).status_code == 404
    resp = client.post(
        f"/customers/{other}/transactions",
        json={"account_id": account_id, "merchant": "Amazon", "amount": 10},
    )
    assert resp.status_code == 404


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        ("/customers", {"name": "   "}),
        ("/customers/{id}/accounts", {"type": "credit"}),
        ("/customers/{id}/accounts", {"opening_balance": -5}),
        (
            "/customers/{id}/transactions",
            {"account_id": "acc_1", "merchant": "Amazon", "amount": 0},
        ),
        ("/customers/{id}/transactions", {"account_id": "acc_1", "merchant": "", "amount": 5}),
        (
            "/customers/{id}/transactions",
            {"account_id": "acc_1", "merchant": "Amazon", "amount": 1.234},
        ),
    ],
)
def test_rejects_invalid_input(client, path, payload):
    customer_id = new_customer(client)

    assert client.post(path.format(id=customer_id), json=payload).status_code == 422


def test_concurrent_debits_are_exact(tmp_path):
    db = Database(str(tmp_path / "bank.db"))
    store = CustomerStore(db)
    customer = store.create_customer("Asha Rao")
    account = store.open_account(customer.customer_id, AccountType.CHECKING, Decimal("100.00"))
    payment = TransactionCreate(account_id=account.account_id, merchant="Cafe", amount="1.10")

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _: store.post_transaction(customer.customer_id, payment), range(50)))

    assert store.accounts(customer.customer_id)[0].balance == Decimal("45.00")
    assert len(store.transactions(customer.customer_id, limit=100)) == 50
    db.close()
