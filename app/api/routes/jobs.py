import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import RepositoryDep, SessionDep, require_api_key
from app.api.schemas import NOT_FOUND, UNAUTHORIZED, JobListOut, JobOut, StatsOut, StatusUpdate
from app.core.domain import JobSort, JobStatus, Market
from app.db.repository import JobFilters

router = APIRouter(prefix="/api", tags=["jobs"], dependencies=[Depends(require_api_key)], responses=UNAUTHORIZED)


@router.get("/jobs", summary="List analyzed jobs")
async def list_jobs(
    repository: RepositoryDep,
    market: Annotated[Market | None, Query(description="Only jobs from this market")] = None,
    min_score: Annotated[int | None, Query(ge=-10_000, le=10_000, description="Minimum score")] = None,
    status_filter: Annotated[JobStatus | None, Query(alias="status", description="Only jobs with this status")] = None,
    include_rejected: Annotated[bool, Query(description="Also return jobs with `qualified: false`")] = False,
    sort: Annotated[JobSort, Query(description="`score`: highest first. `recent`: newest first")] = "score",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> JobListOut:
    """Highest score first, or newest first with `sort=recent`. Rejected jobs need `include_rejected=true`."""
    filters = JobFilters(
        market=market, min_score=min_score, status=status_filter, include_rejected=include_rejected, sort=sort
    )
    total, jobs = await repository.list_jobs(filters, limit=limit, offset=offset)
    return JobListOut(total=total, limit=limit, offset=offset, items=[JobOut.model_validate(j) for j in jobs])


@router.get("/jobs/{job_id}", summary="Get one job", responses=NOT_FOUND)
async def get_job(job_id: uuid.UUID, repository: RepositoryDep) -> JobOut:
    job = await repository.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return JobOut.model_validate(job)


@router.get("/stats", summary="Job counts for the dashboard")
async def get_stats(
    repository: RepositoryDep,
    weeks: Annotated[int, Query(ge=1, le=52, description="How many weeks `per_week` covers, this one included")] = 8,
) -> StatsOut:
    return StatsOut.model_validate(await repository.stats(weeks))


@router.patch("/jobs/{job_id}", summary="Update a job's status", responses=NOT_FOUND)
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
