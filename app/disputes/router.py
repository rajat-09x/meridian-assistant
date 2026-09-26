from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from app.disputes.service import ConflictError, DisputeService, JobNotFoundError
from app.schemas import DisputeCreate, DisputeJob, DisputeStatus, Stats

router = APIRouter(tags=["disputes"])


def get_disputes(request: Request) -> DisputeService:
    return request.app.state.disputes


Disputes = Annotated[DisputeService, Depends(get_disputes)]


@router.post(
    "/disputes",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        200: {"model": DisputeJob, "description": "Existing job for this transaction_id"},
        409: {"description": "transaction_id belongs to another customer's dispute"},
    },
)
async def submit_dispute(body: DisputeCreate, response: Response, disputes: Disputes) -> DisputeJob:
    try:
        job, created = disputes.submit(body)
    except ConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    if not created:
        response.status_code = status.HTTP_200_OK
    return job


@router.get("/disputes")
async def list_disputes(
    disputes: Disputes,
    status_filter: Annotated[DisputeStatus | None, Query(alias="status")] = None,
    customer_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[DisputeJob]:
    return disputes.list(status_filter, customer_id, limit)


@router.get("/disputes/{job_id}", responses={404: {"description": "Unknown job"}})
async def get_dispute(job_id: str, disputes: Disputes) -> DisputeJob:
    try:
        return disputes.get(job_id)
    except JobNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "dispute job not found") from exc


@router.post(
    "/disputes/{job_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    responses={404: {"description": "Unknown job"}, 409: {"description": "Job is not FAILED"}},
)
async def retry_dispute(job_id: str, disputes: Disputes) -> DisputeJob:
    try:
        return disputes.retry(job_id)
    except JobNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "dispute job not found") from exc
    except ConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.get("/stats", tags=["ops"])
async def stats(disputes: Disputes) -> Stats:
    return disputes.stats()
