from app.disputes.store import JobStore
from app.disputes.worker import WorkerPool
from app.schemas import DisputeCreate, DisputeJob, DisputeStatus


class JobNotFoundError(Exception):
    pass


class ConflictError(Exception):
    pass


class DisputeService:
    def __init__(self, store: JobStore, pool: WorkerPool) -> None:
        self._store = store
        self._pool = pool

    def submit(self, data: DisputeCreate) -> tuple[DisputeJob, bool]:
        """Create and enqueue a job. A repeated transaction_id returns the existing job."""
        job, created = self._store.create(data)
        if created:
            self._pool.enqueue(job.job_id)
        elif job.customer_id != data.customer_id:
            raise ConflictError("transaction_id is already disputed by another customer")
        return job, created

    def get(self, job_id: str) -> DisputeJob:
        job = self._store.get(job_id)
        if job is None:
            raise JobNotFoundError(job_id)
        return job

    def list(self, status: DisputeStatus | None, limit: int) -> list[DisputeJob]:
        return self._store.list_jobs(status, limit)

    def retry(self, job_id: str) -> DisputeJob:
        job = self._store.requeue(job_id)
        if job is None:
            current = self.get(job_id)
            raise ConflictError(f"job is {current.status}; only FAILED jobs can be retried")
        self._pool.enqueue(job.job_id)
        return job
