from fastapi.testclient import TestClient

from app.llm.mock import MockLLMProvider
from app.main import create_app


def submit(client, txn):
    payload = {
        "customer_id": "cust_001",
        "transaction_id": txn,
        "amount": 50,
        "dispute_reason": "Charged twice",
    }
    return client.post("/disputes", json=payload).json()["job_id"]


def test_empty_stats(client):
    assert client.get("/stats").json() == {
        "queue_depth": 0,
        "jobs_by_status": {"QUEUED": 0, "RUNNING": 0, "DONE": 0, "FAILED": 0},
        "avg_processing_seconds": None,
    }


def test_stats_after_processing(client, llm, wait_for_status):
    llm.latency = 0.02
    for i in range(5):
        wait_for_status(submit(client, f"txn_ok_{i}"), "DONE")
    llm.failure_rate = 1.0
    wait_for_status(submit(client, "txn_bad"), "FAILED")

    stats = client.get("/stats").json()

    assert stats["queue_depth"] == 0
    assert stats["jobs_by_status"] == {"QUEUED": 0, "RUNNING": 0, "DONE": 5, "FAILED": 1}
    assert stats["avg_processing_seconds"] >= 0.02


def test_queue_depth_reflects_backlog(settings):
    settings = settings.model_copy(update={"worker_count": 1})
    app = create_app(settings, llm=MockLLMProvider(latency=0.5))

    with TestClient(app) as client:
        for i in range(4):
            submit(client, f"txn_{i}")
        stats = client.get("/stats").json()

    assert stats["queue_depth"] >= 3
    counts = stats["jobs_by_status"]
    assert counts["QUEUED"] + counts["RUNNING"] == 4
