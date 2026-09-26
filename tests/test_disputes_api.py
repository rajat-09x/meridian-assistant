import pytest

PAYLOAD = {
    "customer_id": "cust_001",
    "transaction_id": "txn_9002",
    "amount": 129.99,
    "dispute_reason": "I was charged twice for the same Amazon order",
}


def submit(client, **changes):
    return client.post("/disputes", json={**PAYLOAD, **changes})


def test_submit_returns_202_and_job_gets_enriched(client, wait_for_status):
    resp = submit(client)

    assert resp.status_code == 202
    job = resp.json()
    assert job["status"] == "QUEUED"
    assert job["attempts"] == 0
    assert job["amount"] == "129.99"
    assert job["enrichment"] is None

    done = wait_for_status(job["job_id"], "DONE")
    assert done["attempts"] == 1
    assert done["enrichment"]["dispute_category"] == "BILLING_ERROR"
    assert done["enrichment"]["risk_level"] == "LOW"
    assert done["created_at"] <= done["started_at"] <= done["finished_at"]


def test_resubmitting_a_transaction_returns_the_existing_job(client, llm, wait_for_status):
    first = submit(client).json()
    wait_for_status(first["job_id"], "DONE")

    again = submit(client, dispute_reason="Sent again from the mobile app")

    assert again.status_code == 200
    assert again.json()["job_id"] == first["job_id"]
    assert again.json()["status"] == "DONE"
    assert len(llm.calls) == 1


def test_transaction_disputed_by_another_customer_conflicts(client):
    submit(client)

    resp = submit(client, customer_id="cust_002")

    assert resp.status_code == 409


@pytest.mark.parametrize(
    "changes",
    [
        {"amount": 0},
        {"amount": -10},
        {"amount": 12.345},
        {"amount": "lots"},
        {"transaction_id": ""},
        {"transaction_id": "txn 1; DROP TABLE"},
        {"dispute_reason": " "},
        {"customer_id": None},
    ],
)
def test_rejects_invalid_disputes(client, changes):
    assert submit(client, **changes).status_code == 422


def test_unknown_job(client):
    assert client.get("/disputes/does-not-exist").status_code == 404
    assert client.post("/disputes/does-not-exist/retry").status_code == 404


def test_failed_job_is_listed_and_can_be_retried(client, llm, wait_for_status):
    llm.failure_rate = 1.0
    job_id = submit(client).json()["job_id"]

    failed = wait_for_status(job_id, "FAILED")
    assert failed["attempts"] == 3
    assert failed["last_error"]
    listed = client.get("/disputes", params={"status": "FAILED"}).json()
    assert [j["job_id"] for j in listed] == [job_id]
    assert client.get("/disputes", params={"status": "DONE"}).json() == []

    llm.failure_rate = 0.0
    resp = client.post(f"/disputes/{job_id}/retry")

    assert resp.status_code == 202
    assert resp.json()["status"] == "QUEUED"
    assert resp.json()["attempts"] == 0
    done = wait_for_status(job_id, "DONE")
    assert done["attempts"] == 1
    assert done["last_error"] is None


def test_only_failed_jobs_can_be_retried(client, wait_for_status):
    job_id = submit(client).json()["job_id"]
    wait_for_status(job_id, "DONE")

    assert client.post(f"/disputes/{job_id}/retry").status_code == 409


def test_status_filter_is_validated(client):
    assert client.get("/disputes", params={"status": "LOST"}).status_code == 422


def test_many_disputes_all_complete(client, wait_for_status):
    ids = [submit(client, transaction_id=f"txn_{i}").json()["job_id"] for i in range(20)]

    for job_id in ids:
        wait_for_status(job_id, "DONE")
    assert len(client.get("/disputes", params={"status": "DONE"}).json()) == 20


def test_list_can_filter_by_customer(client, llm, wait_for_status):
    mine = submit(client, transaction_id="txn_a").json()["job_id"]
    wait_for_status(mine, "DONE")
    llm.failure_rate = 1.0
    failed = submit(client, transaction_id="txn_b").json()["job_id"]
    wait_for_status(failed, "FAILED")
    submit(client, transaction_id="txn_c", customer_id="cust_002")

    ids = [j["job_id"] for j in client.get("/disputes", params={"customer_id": "cust_001"}).json()]
    only_failed = client.get("/disputes", params={"customer_id": "cust_001", "status": "FAILED"})

    assert ids == [failed, mine]
    assert [j["job_id"] for j in only_failed.json()] == [failed]
