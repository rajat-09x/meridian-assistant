from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

from app.db import Database
from app.disputes.store import JobStore
from app.schemas import DisputeCreate, DisputeEnrichment, DisputeStatus

ENRICHMENT = DisputeEnrichment(
    risk_level="LOW", dispute_category="BILLING_ERROR", summary="Duplicate charge"
)


def dispute(txn: str = "txn_1", amount: str = "42") -> DisputeCreate:
    return DisputeCreate(
        customer_id="cust_001", transaction_id=txn, amount=amount, dispute_reason="Charged twice"
    )


@pytest.fixture
def store(tmp_path):
    db = Database(str(tmp_path / "jobs.db"))
    yield JobStore(db)
    db.close()


def test_create_is_idempotent_on_transaction_id(store):
    job, created = store.create(dispute())
    again, created_again = store.create(dispute(amount="99.00"))

    assert created and not created_again
    assert again.job_id == job.job_id
    assert again.amount == Decimal("42.00")
    assert job.status is DisputeStatus.QUEUED
    assert job.attempts == 0


def test_concurrent_creates_insert_once(store):
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: store.create(dispute()), range(20)))

    assert sum(created for _, created in results) == 1
    assert len({job.job_id for job, _ in results}) == 1


def test_job_can_only_be_claimed_once(store):
    job, _ = store.create(dispute())

    claimed = store.claim(job.job_id)

    assert claimed.status is DisputeStatus.RUNNING
    assert claimed.started_at is not None
    assert store.claim(job.job_id) is None


def test_complete_and_fail(store):
    ok, _ = store.create(dispute("txn_ok"))
    bad, _ = store.create(dispute("txn_bad"))
    store.claim(ok.job_id)
    store.claim(bad.job_id)

    store.record_failure(ok.job_id, 1, "timeout")
    store.complete(ok.job_id, 2, ENRICHMENT)
    store.fail(bad.job_id, "upstream 503", attempts=3)

    done = store.get(ok.job_id)
    assert done.status is DisputeStatus.DONE
    assert done.attempts == 2
    assert done.enrichment == ENRICHMENT
    assert done.last_error == "timeout"
    assert done.finished_at >= done.started_at
    failed = store.get(bad.job_id)
    assert failed.status is DisputeStatus.FAILED
    assert failed.last_error == "upstream 503"
    assert [j.job_id for j in store.list_jobs(DisputeStatus.FAILED)] == [bad.job_id]


def test_only_failed_jobs_can_be_requeued(store):
    job, _ = store.create(dispute())
    assert store.requeue(job.job_id) is None

    store.claim(job.job_id)
    store.fail(job.job_id, "boom", attempts=3)
    requeued = store.requeue(job.job_id)

    assert requeued.status is DisputeStatus.QUEUED
    assert requeued.attempts == 0
    assert requeued.last_error is None
    assert store.requeue(job.job_id) is None


def test_recover_requeues_jobs_interrupted_by_restart(tmp_path):
    path = str(tmp_path / "jobs.db")
    db = Database(path)
    store = JobStore(db)
    running, _ = store.create(dispute("txn_running"))
    queued, _ = store.create(dispute("txn_queued"))
    store.claim(running.job_id)
    db.close()

    db = Database(path)
    reopened = JobStore(db)
    assert reopened.recover() == [running.job_id, queued.job_id]
    assert reopened.get(running.job_id).status is DisputeStatus.QUEUED
    db.close()


def test_stats(store):
    assert set(store.count_by_status().values()) == {0}
    assert store.avg_processing_seconds() is None

    job, _ = store.create(dispute())
    store.claim(job.job_id)
    store.complete(job.job_id, 1, ENRICHMENT)

    assert store.count_by_status()[DisputeStatus.DONE] == 1
    assert store.avg_processing_seconds() >= 0
