import sqlite3
import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from app.db import Database
from app.schemas import DisputeCreate, DisputeEnrichment, DisputeJob, DisputeStatus

SCHEMA = """
CREATE TABLE IF NOT EXISTS dispute_jobs (
    job_id         TEXT PRIMARY KEY,
    customer_id    TEXT NOT NULL,
    transaction_id TEXT NOT NULL UNIQUE,
    amount         TEXT NOT NULL,
    dispute_reason TEXT NOT NULL,
    status         TEXT NOT NULL,
    attempts       INTEGER NOT NULL DEFAULT 0,
    last_error     TEXT,
    enrichment     TEXT,
    created_at     REAL NOT NULL,
    updated_at     REAL NOT NULL,
    started_at     REAL,
    finished_at    REAL
);
CREATE INDEX IF NOT EXISTS ix_dispute_jobs_status ON dispute_jobs (status, created_at);
CREATE INDEX IF NOT EXISTS ix_dispute_jobs_customer ON dispute_jobs (customer_id, created_at);
"""


class JobStore:
    """Dispute jobs in SQLite.

    State changes are conditional updates (`... WHERE status = ?`), so two callers racing
    on the same job can't both win.
    """

    def __init__(self, db: Database) -> None:
        self._db = db.conn
        self._lock = db.lock
        with self._lock:
            self._db.executescript(SCHEMA)

    def create(self, data: DisputeCreate) -> tuple[DisputeJob, bool]:
        """Insert a QUEUED job, or return the existing one for the same transaction_id."""
        now = time.time()
        with self._lock:
            cur = self._db.execute(
                """
                INSERT INTO dispute_jobs (job_id, customer_id, transaction_id, amount,
                                          dispute_reason, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (transaction_id) DO NOTHING
                """,
                (
                    str(uuid.uuid4()),
                    data.customer_id,
                    data.transaction_id,
                    str(data.amount),
                    data.dispute_reason,
                    DisputeStatus.QUEUED,
                    now,
                    now,
                ),
            )
            row = self._db.execute(
                "SELECT * FROM dispute_jobs WHERE transaction_id = ?", (data.transaction_id,)
            ).fetchone()
        return _to_job(row), cur.rowcount == 1

    def get(self, job_id: str) -> DisputeJob | None:
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM dispute_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
        return _to_job(row) if row else None

    def list_jobs(
        self,
        status: DisputeStatus | None = None,
        customer_id: str | None = None,
        limit: int = 100,
    ) -> list[DisputeJob]:
        filters, params = [], []
        if status:
            filters.append("status = ?")
            params.append(status)
        if customer_id:
            filters.append("customer_id = ?")
            params.append(customer_id)
        where = f"WHERE {' AND '.join(filters)}" if filters else ""
        query = f"SELECT * FROM dispute_jobs {where} ORDER BY created_at DESC LIMIT ?"
        with self._lock:
            rows = self._db.execute(query, [*params, limit]).fetchall()
        return [_to_job(r) for r in rows]

    def claim(self, job_id: str) -> DisputeJob | None:
        """QUEUED -> RUNNING. Returns None if the job isn't queued any more."""
        now = time.time()
        with self._lock:
            cur = self._db.execute(
                """
                UPDATE dispute_jobs SET status = ?, started_at = ?, updated_at = ?
                WHERE job_id = ? AND status = ?
                """,
                (DisputeStatus.RUNNING, now, now, job_id, DisputeStatus.QUEUED),
            )
        return self.get(job_id) if cur.rowcount == 1 else None

    def record_failure(self, job_id: str, attempts: int, error: str) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE dispute_jobs SET attempts = ?, last_error = ?, updated_at = ? "
                "WHERE job_id = ?",
                (attempts, error, time.time(), job_id),
            )

    def complete(self, job_id: str, attempts: int, enrichment: DisputeEnrichment) -> None:
        self._finish(job_id, DisputeStatus.DONE, attempts, enrichment=enrichment)

    def fail(self, job_id: str, error: str, attempts: int | None = None) -> None:
        self._finish(job_id, DisputeStatus.FAILED, attempts, error=error)

    def requeue(self, job_id: str) -> DisputeJob | None:
        """FAILED -> QUEUED with a fresh attempt budget. Returns None if the job isn't FAILED."""
        with self._lock:
            cur = self._db.execute(
                """
                UPDATE dispute_jobs
                SET status = ?, attempts = 0, last_error = NULL, started_at = NULL,
                    finished_at = NULL, updated_at = ?
                WHERE job_id = ? AND status = ?
                """,
                (DisputeStatus.QUEUED, time.time(), job_id, DisputeStatus.FAILED),
            )
        return self.get(job_id) if cur.rowcount == 1 else None

    def recover(self) -> list[str]:
        """Re-queue jobs a previous process left RUNNING. Returns queued ids, oldest first."""
        with self._lock:
            self._db.execute(
                "UPDATE dispute_jobs SET status = ?, updated_at = ? WHERE status = ?",
                (DisputeStatus.QUEUED, time.time(), DisputeStatus.RUNNING),
            )
            rows = self._db.execute(
                "SELECT job_id FROM dispute_jobs WHERE status = ? ORDER BY created_at",
                (DisputeStatus.QUEUED,),
            ).fetchall()
        return [r["job_id"] for r in rows]

    def count_by_status(self) -> dict[DisputeStatus, int]:
        with self._lock:
            rows = self._db.execute(
                "SELECT status, COUNT(*) AS n FROM dispute_jobs GROUP BY status"
            ).fetchall()
        counts = dict.fromkeys(DisputeStatus, 0)
        counts.update({DisputeStatus(r["status"]): r["n"] for r in rows})
        return counts

    def avg_processing_seconds(self) -> float | None:
        """Mean time from first pickup to DONE, retries and backoff included."""
        with self._lock:
            row = self._db.execute(
                "SELECT AVG(finished_at - started_at) AS avg FROM dispute_jobs WHERE status = ?",
                (DisputeStatus.DONE,),
            ).fetchone()
        return row["avg"]

    def _finish(
        self,
        job_id: str,
        status: DisputeStatus,
        attempts: int | None,
        *,
        enrichment: DisputeEnrichment | None = None,
        error: str | None = None,
    ) -> None:
        now = time.time()
        with self._lock:
            self._db.execute(
                """
                UPDATE dispute_jobs
                SET status = ?, attempts = COALESCE(?, attempts), enrichment = ?,
                    last_error = COALESCE(?, last_error), finished_at = ?, updated_at = ?
                WHERE job_id = ? AND status = ?
                """,
                (
                    status,
                    attempts,
                    enrichment.model_dump_json() if enrichment else None,
                    error,
                    now,
                    now,
                    job_id,
                    DisputeStatus.RUNNING,
                ),
            )


def _ts(value: float | None) -> datetime | None:
    return datetime.fromtimestamp(value, UTC) if value is not None else None


def _to_job(row: sqlite3.Row) -> DisputeJob:
    enrichment = row["enrichment"]
    return DisputeJob(
        job_id=row["job_id"],
        customer_id=row["customer_id"],
        transaction_id=row["transaction_id"],
        amount=Decimal(row["amount"]),
        dispute_reason=row["dispute_reason"],
        status=DisputeStatus(row["status"]),
        attempts=row["attempts"],
        last_error=row["last_error"],
        enrichment=DisputeEnrichment.model_validate_json(enrichment) if enrichment else None,
        created_at=_ts(row["created_at"]),
        updated_at=_ts(row["updated_at"]),
        started_at=_ts(row["started_at"]),
        finished_at=_ts(row["finished_at"]),
    )
