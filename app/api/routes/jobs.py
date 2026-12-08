import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import RepositoryDep, SessionDep, require_api_key
from app.api.schemas import JobListOut, JobOut, JobStatus, MarketName, StatusUpdate
from app.db.repository import JobFilters

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("", response_model=JobListOut)
async def list_jobs(
    repository: RepositoryDep,
    market: MarketName | None = None,
    min_score: Annotated[int | None, Query(ge=-10_000, le=10_000)] = None,
    status_filter: Annotated[JobStatus | None, Query(alias="status")] = None,
    include_rejected: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> JobListOut:
    filters = JobFilters(market=market, min_score=min_score, status=status_filter, include_rejected=include_rejected)
    total, jobs = await repository.list_jobs(filters, limit=limit, offset=offset)
    return JobListOut(total=total, limit=limit, offset=offset, items=[JobOut.model_validate(j) for j in jobs])


@router.patch("/{job_id}", response_model=JobOut, dependencies=[Depends(require_api_key)])
async def update_job_status(
    job_id: uuid.UUID,
    update: StatusUpdate,
    repository: RepositoryDep,
    session: SessionDep,
) -> JobOut:
    job = await repository.update_status(job_id, update.status)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    await session.commit()
    return JobOut.model_validate(job)
