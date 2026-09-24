import asyncio
import logging
import random

from app.disputes.enrichment import DisputeEnricher
from app.disputes.store import JobStore
from app.llm.base import LLMError

logger = logging.getLogger(__name__)


def backoff_delay(attempt: int, base: float, cap: float = 30.0) -> float:
    """base * 2^(attempt-1), capped, with jitter so retries from many jobs don't line up."""
    delay = min(cap, base * 2 ** (attempt - 1))
    return random.uniform(delay / 2, delay)


class WorkerPool:
    """Enriches dispute jobs in the background.

    SQLite holds the job state; the asyncio queue only carries job ids. A worker has to
    claim a job (QUEUED -> RUNNING) before touching it, so an id queued twice runs once.
    """

    def __init__(
        self,
        store: JobStore,
        enricher: DisputeEnricher,
        *,
        workers: int = 4,
        max_attempts: int = 3,
        backoff_base: float = 0.5,
    ) -> None:
        self._store = store
        self._enricher = enricher
        self._workers = workers
        self._max_attempts = max_attempts
        self._backoff_base = backoff_base
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._tasks: list[asyncio.Task[None]] = []

    @property
    def queue_depth(self) -> int:
        return self._queue.qsize()

    def enqueue(self, job_id: str) -> None:
        self._queue.put_nowait(job_id)

    async def start(self) -> None:
        for job_id in self._store.recover():
            self.enqueue(job_id)
        self._tasks = [
            asyncio.create_task(self._run(), name=f"dispute-worker-{i}")
            for i in range(self._workers)
        ]

    async def stop(self) -> None:
        # Jobs cut off mid-flight stay RUNNING and are picked up again by recover().
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []

    async def join(self) -> None:
        await self._queue.join()

    async def _run(self) -> None:
        while True:
            job_id = await self._queue.get()
            try:
                await self._process(job_id)
            except Exception as exc:
                logger.exception("job %s crashed", job_id)
                self._store.fail(job_id, f"internal error: {exc!r}")
            finally:
                self._queue.task_done()

    async def _process(self, job_id: str) -> None:
        job = self._store.claim(job_id)
        if job is None:
            return

        for attempt in range(job.attempts + 1, self._max_attempts + 1):
            try:
                enrichment = await self._enricher.enrich(job)
            except LLMError as exc:
                error = f"{type(exc).__name__}: {exc}"
                logger.warning(
                    "job %s attempt %d/%d failed: %s", job_id, attempt, self._max_attempts, error
                )
                if not exc.retryable or attempt == self._max_attempts:
                    self._store.fail(job_id, error, attempts=attempt)
                    return
                self._store.record_failure(job_id, attempt, error)
                await asyncio.sleep(backoff_delay(attempt, self._backoff_base))
            else:
                self._store.complete(job_id, attempt, enrichment)
                logger.info("job %s done after %d attempt(s)", job_id, attempt)
                return

        self._store.fail(job_id, "no attempts left")
