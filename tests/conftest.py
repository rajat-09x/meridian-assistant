import time

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.mock import MockLLMProvider
from app.main import create_app


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        database_path=str(tmp_path / "test.db"),
        retry_backoff_seconds=0.01,
    )


@pytest.fixture
def llm() -> MockLLMProvider:
    return MockLLMProvider()


@pytest.fixture
def client(settings: Settings, llm: MockLLMProvider):
    with TestClient(create_app(settings, llm=llm)) as c:
        yield c


@pytest.fixture
def chat(client: TestClient):
    def send(message: str, session: str = "sess_1", customer: str = "cust_001"):
        payload = {"customer_id": customer, "session_id": session, "message": message}
        return client.post("/assistant/chat", json=payload)

    return send


@pytest.fixture
def wait_for_status(client: TestClient):
    """Poll GET /disputes/{id} until the job reaches one of `statuses`."""

    def wait(job_id: str, *statuses: str, timeout: float = 5.0) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            job = client.get(f"/disputes/{job_id}").json()
            if job["status"] in statuses:
                return job
            if time.monotonic() > deadline:
                raise AssertionError(f"job {job_id} still {job['status']}, expected {statuses}")
            time.sleep(0.01)

    return wait


@pytest.fixture
def make_customer(client: TestClient):
    """Create a customer with one account per balance; payments go to the first account."""

    def make(name: str = "Asha Rao", balances=(2450.10,), payments=()) -> str:
        customer_id = client.post("/customers", json={"name": name}).json()["customer_id"]
        account_ids = [
            client.post(
                f"/customers/{customer_id}/accounts", json={"opening_balance": balance}
            ).json()["account_id"]
            for balance in balances
        ]
        for merchant, amount in payments:
            client.post(
                f"/customers/{customer_id}/transactions",
                json={"account_id": account_ids[0], "merchant": merchant, "amount": amount},
            )
        return customer_id

    return make
