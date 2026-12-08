import secrets
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import APIKeyHeader
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.analyzer import BatchResult, analyze_batch
from app.core.domain import JobPosting
from app.db.models import Job
from app.db.repository import SqlJobRepository

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        yield session


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_repository(session: SessionDep) -> SqlJobRepository:
    return SqlJobRepository(session)


RepositoryDep = Annotated[SqlJobRepository, Depends(get_repository)]
BatchAnalyzer = Callable[[Sequence[JobPosting]], Awaitable[BatchResult[Job]]]


def get_batch_analyzer(
    request: Request, repository: RepositoryDep, session: SessionDep, settings: SettingsDep
) -> BatchAnalyzer:
    async def run(jobs: Sequence[JobPosting]) -> BatchResult[Job]:
        result = await analyze_batch(jobs, repository, request.app.state.ai, settings)
        await session.commit()
        return result

    return run


AnalyzerDep = Annotated[BatchAnalyzer, Depends(get_batch_analyzer)]


def require_api_key(settings: SettingsDep, api_key: Annotated[str | None, Depends(_api_key_header)]) -> None:
    expected = settings.api_key.get_secret_value().encode()
    if api_key is None or not secrets.compare_digest(api_key.encode(), expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
            headers={"WWW-Authenticate": "ApiKey"},
        )
