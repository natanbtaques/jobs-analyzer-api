import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import RepositoryDep, SessionDep, require_api_key
from app.api.schemas import NOT_FOUND, UNAUTHORIZED, JobListOut, JobOut, StatusUpdate
from app.core.domain import JobStatus, Market
from app.db.repository import JobFilters

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("", summary="List analyzed jobs")
async def list_jobs(
    repository: RepositoryDep,
    market: Annotated[Market | None, Query(description="Only jobs from this market")] = None,
    min_score: Annotated[int | None, Query(ge=-10_000, le=10_000, description="Minimum score")] = None,
    status_filter: Annotated[JobStatus | None, Query(alias="status", description="Only jobs with this status")] = None,
    include_rejected: Annotated[bool, Query(description="Also return jobs with `qualified: false`")] = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> JobListOut:
    """Jobs ordered by score, highest first. Rejected jobs are hidden unless `include_rejected=true`."""
    filters = JobFilters(market=market, min_score=min_score, status=status_filter, include_rejected=include_rejected)
    total, jobs = await repository.list_jobs(filters, limit=limit, offset=offset)
    return JobListOut(total=total, limit=limit, offset=offset, items=[JobOut.model_validate(j) for j in jobs])


@router.patch(
    "/{job_id}",
    summary="Update a job's status",
    dependencies=[Depends(require_api_key)],
    responses={**UNAUTHORIZED, **NOT_FOUND},
)
async def update_job_status(
    job_id: uuid.UUID,
    update: StatusUpdate,
    repository: RepositoryDep,
    session: SessionDep,
) -> JobOut:
    """Mark a job as `new`, `applied` or `ignored`."""
    job = await repository.update_status(job_id, update.status)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    await session.commit()
    return JobOut.model_validate(job)
