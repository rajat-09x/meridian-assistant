import pytest

from app.db import Database
from app.disputes.enrichment import DisputeEnricher
from app.disputes.store import JobStore
from app.disputes.worker import WorkerPool, backoff_delay
from app.llm.base import LLMRequestError, LLMTimeoutError, LLMUnavailableError
from app.llm.mock import MockLLMProvider
from app.schemas import DisputeCategory, DisputeCreate, DisputeStatus, RiskLevel

REASON = "I was charged twice for the same order"


class ConcurrencyProbe(MockLLMProvider):
    def __init__(self) -> None:
        super().__init__(latency=0.05)
        self.in_flight = 0
        self.peak = 0

    async def complete(self, *args, **kwargs):
        self.in_flight += 1
        self.peak = max(self.peak, self.in_flight)
        try:
            return await super().complete(*args, **kwargs)
        finally:
            self.in_flight -= 1


@pytest.fixture
def store(tmp_path):
    db = Database(str(tmp_path / "jobs.db"))
    yield JobStore(db)
    db.close()


@pytest.fixture
async def start_pool(store):
    pools: list[WorkerPool] = []

    async def start(llm, *, workers: int = 2, llm_timeout: float = 1.0) -> WorkerPool:
        enricher = DisputeEnricher(llm, timeout=llm_timeout)
        pool = WorkerPool(store, enricher, workers=workers, max_attempts=3, backoff_base=0.001)
        await pool.start()
        pools.append(pool)
        return pool

    yield start
    for pool in pools:
        await pool.stop()


def submit(store, pool, txn="txn_1", reason=REASON, amount="129.99") -> str:
    data = DisputeCreate(
        customer_id="cust_001", transaction_id=txn, amount=amount, dispute_reason=reason
    )
    job, _ = store.create(data)
    pool.enqueue(job.job_id)
    return job.job_id


async def test_enriches_job(store, start_pool):
    pool = await start_pool(MockLLMProvider())

    job_id = submit(store, pool)
    await pool.join()

    job = store.get(job_id)
    assert job.status is DisputeStatus.DONE
    assert job.attempts == 1
    assert job.enrichment.dispute_category is DisputeCategory.BILLING_ERROR
    assert job.enrichment.risk_level is RiskLevel.LOW
    assert "txn_1" in job.enrichment.summary
    assert job.started_at <= job.finished_at


async def test_transient_failures_are_retried(store, start_pool):
    llm = MockLLMProvider()
    llm.script(LLMUnavailableError("503"), LLMTimeoutError("slow"))
    pool = await start_pool(llm)

    job_id = submit(store, pool)
    await pool.join()

    job = store.get(job_id)
    assert job.status is DisputeStatus.DONE
    assert job.attempts == 3
    assert "slow" in job.last_error


async def test_invalid_output_counts_as_a_failed_attempt(store, start_pool):
    llm = MockLLMProvider()
    llm.script('{"risk_level": "EXTREME"}')
    pool = await start_pool(llm)

    job_id = submit(store, pool)
    await pool.join()

    job = store.get(job_id)
    assert job.status is DisputeStatus.DONE
    assert job.attempts == 2


async def test_fails_after_max_attempts(store, start_pool):
    llm = MockLLMProvider(failure_rate=1.0)
    pool = await start_pool(llm)

    job_id = submit(store, pool)
    await pool.join()

    job = store.get(job_id)
    assert job.status is DisputeStatus.FAILED
    assert job.attempts == 3
    assert job.enrichment is None
    assert "simulated" in job.last_error
    assert len(llm.calls) == 3


async def test_non_retryable_error_fails_immediately(store, start_pool):
    llm = MockLLMProvider()
    llm.script(LLMRequestError("401 invalid api key"))
    pool = await start_pool(llm)

    job_id = submit(store, pool)
    await pool.join()

    job = store.get(job_id)
    assert job.status is DisputeStatus.FAILED
    assert job.attempts == 1
    assert "401" in job.last_error


async def test_slow_model_times_out(store, start_pool):
    pool = await start_pool(MockLLMProvider(latency=1), llm_timeout=0.02)

    job_id = submit(store, pool)
    await pool.join()

    job = store.get(job_id)
    assert job.status is DisputeStatus.FAILED
    assert job.attempts == 3
    assert job.last_error.startswith("LLMTimeoutError")


async def test_jobs_run_concurrently(store, start_pool):
    llm = ConcurrencyProbe()
    pool = await start_pool(llm, workers=4)

    job_ids = [submit(store, pool, txn=f"txn_{i}") for i in range(12)]
    await pool.join()

    assert all(store.get(j).status is DisputeStatus.DONE for j in job_ids)
    assert llm.peak == 4
    assert len(llm.calls) == 12


async def test_job_queued_twice_is_processed_once(store, start_pool):
    llm = MockLLMProvider()
    pool = await start_pool(llm)

    job_id = submit(store, pool)
    pool.enqueue(job_id)
    await pool.join()

    assert store.get(job_id).status is DisputeStatus.DONE
    assert len(llm.calls) == 1


async def test_start_picks_up_jobs_left_by_previous_run(store, start_pool):
    queued, _ = store.create(
        DisputeCreate(customer_id="c1", transaction_id="t1", amount=10, dispute_reason=REASON)
    )
    interrupted, _ = store.create(
        DisputeCreate(customer_id="c1", transaction_id="t2", amount=10, dispute_reason=REASON)
    )
    store.claim(interrupted.job_id)

    pool = await start_pool(MockLLMProvider())
    await pool.join()

    assert store.get(queued.job_id).status is DisputeStatus.DONE
    assert store.get(interrupted.job_id).status is DisputeStatus.DONE


def test_backoff_grows_exponentially_with_jitter():
    for attempt, ceiling in [(1, 0.5), (2, 1.0), (3, 2.0)]:
        delays = [backoff_delay(attempt, base=0.5) for _ in range(50)]
        assert all(ceiling / 2 <= d <= ceiling for d in delays)
    assert backoff_delay(20, base=0.5, cap=30) <= 30
