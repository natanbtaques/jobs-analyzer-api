import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.analyzer import NewJob
from app.db.models import Job


@dataclass(frozen=True, slots=True)
class JobFilters:
    market: str | None = None
    min_score: int | None = None
    status: str | None = None
    include_rejected: bool = False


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
        rows = await self._session.scalars(
            query.order_by(Job.score.desc(), Job.created_at.desc(), Job.id).limit(limit).offset(offset)
        )
        return total or 0, list(rows)

    async def update_status(self, job_id: uuid.UUID, status: str) -> Job | None:
        job = await self._session.get(Job, job_id)
        if job is None:
            return None
        job.status = status
        await self._session.flush()
        await self._session.refresh(job)
        return job
