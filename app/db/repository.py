import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, get_args

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.core.analyzer import NewJob
from app.core.domain import JobStatus, Market, RejectionReason
from app.db.models import Job


@dataclass(frozen=True, slots=True)
class JobFilters:
    market: str | None = None
    min_score: int | None = None
    status: str | None = None
    include_rejected: bool = False
    sort: str = "score"


@dataclass(frozen=True, slots=True)
class WeekCount:
    week: date
    received: int
    qualified: int


@dataclass(frozen=True, slots=True)
class JobStats:
    total: int
    qualified: int
    ai_analyzed: int
    by_status: dict[str, int] = field(default_factory=dict)
    by_market: dict[str, int] = field(default_factory=dict)
    rejected_by_reason: dict[str, int] = field(default_factory=dict)
    per_week: list[WeekCount] = field(default_factory=list)


class SqlJobRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find_by_dedup_keys(self, keys: Sequence[str]) -> dict[str, Job]:
        if not keys:
            return {}
        rows = await self._session.scalars(select(Job).where(Job.dedup_key.in_(keys)))
        return {job.dedup_key: job for job in rows}

    async def insert_if_absent(self, job: NewJob) -> tuple[Job, bool]:
        # ON CONFLICT handles a concurrent request inserting the same job between lookup and insert
        statement = (
            insert(Job)
            .values(id=uuid.uuid4(), **asdict(job))
            .on_conflict_do_nothing(index_elements=[Job.dedup_key])
            .returning(Job.id)
        )
        inserted_id = await self._session.scalar(statement)
        if inserted_id is not None:
            return await self._session.get_one(Job, inserted_id), True
        existing = await self._session.scalars(select(Job).where(Job.dedup_key == job.dedup_key))
        return existing.one(), False

    async def list_jobs(self, filters: JobFilters, limit: int, offset: int) -> tuple[int, list[Job]]:
        query = select(Job)
        if not filters.include_rejected:
            query = query.where(Job.qualified.is_(True))
        if filters.market is not None:
            query = query.where(Job.market == filters.market)
        if filters.min_score is not None:
            query = query.where(Job.score >= filters.min_score)
        if filters.status is not None:
            query = query.where(Job.status == filters.status)

        total = await self._session.scalar(select(func.count()).select_from(query.subquery()))
        if filters.sort == "recent":
            order = (Job.created_at.desc(), Job.score.desc(), Job.id)
        else:
            order = (Job.score.desc(), Job.created_at.desc(), Job.id)
        rows = await self._session.scalars(query.order_by(*order).limit(limit).offset(offset))
        return total or 0, list(rows)

    async def get_job(self, job_id: uuid.UUID) -> Job | None:
        return await self._session.get(Job, job_id)

    async def stats(self, weeks: int) -> JobStats:
        totals = (
            await self._session.execute(
                select(
                    func.count(),
                    func.count().filter(Job.qualified.is_(True)),
                    # A job without analysis stores JSON null, which IS NOT NULL does not exclude
                    func.count().filter(func.jsonb_typeof(Job.ai_analysis) == "object"),
                )
            )
        ).one()

        async def count_by(
            column: InstrumentedAttribute[Any], literal: object, condition: ColumnElement[bool]
        ) -> dict[str, int]:
            rows = await self._session.execute(select(column, func.count()).where(condition).group_by(column))
            counts: dict[str, int] = {key: count for key, count in rows}
            return {key: counts.get(key, 0) for key in get_args(literal)}

        week = func.date_trunc("week", Job.created_at)
        since = func.date_trunc("week", func.now()) - func.make_interval(0, 0, weeks - 1)
        week_rows = await self._session.execute(
            select(week, func.count(), func.count().filter(Job.qualified.is_(True)))
            .where(Job.created_at >= since)
            .group_by(week)
            .order_by(week)
        )
        return JobStats(
            total=totals[0],
            qualified=totals[1],
            ai_analyzed=totals[2],
            by_status=await count_by(Job.status, JobStatus, Job.qualified.is_(True)),
            by_market=await count_by(Job.market, Market, Job.qualified.is_(True)),
            rejected_by_reason=await count_by(Job.rejection_reason, RejectionReason, Job.qualified.is_(False)),
            per_week=[WeekCount(start.date(), received, qualified) for start, received, qualified in week_rows],
        )

    async def update_status(self, job_id: uuid.UUID, status: str) -> Job | None:
        job = await self._session.get(Job, job_id)
        if job is None:
            return None
        job.status = status
        await self._session.flush()
        await self._session.refresh(job)
        return job
