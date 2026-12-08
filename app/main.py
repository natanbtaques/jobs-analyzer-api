import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.routes import analyze, health, jobs
from app.config import Settings, get_settings
from app.core.ai import AIAnalyzer

logger = logging.getLogger(__name__)

API_DESCRIPTION = """
Analysis service of the job scraper. It receives job postings, **scores** them against the candidate's profile,
asks an LLM for a short **analysis** of the best ones, and **stores** the results.

1. **Dedup**: a job already stored is returned as is (`duplicate: true`), with no new analysis.
2. **Score**: keyword points plus bonuses and penalties. The response explains each one in `breakdown`.
3. **AI**: the 5 best new jobs of a request get an analysis (company, role, fit, flags).

Write endpoints require the `X-API-Key` header.
"""

OPENAPI_TAGS = [
    {"name": "analyze", "description": "Send jobs to be scored, analyzed and stored. Used by the scraper."},
    {"name": "jobs", "description": "Read and triage stored jobs. Used by the dashboard."},
    {"name": "health", "description": "Service status."},
]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    # Built here, not in lifespan, because Mangum runs with lifespan="off"; neither call does I/O.
    # hide_parameters keeps job data out of SQLAlchemy error messages.
    engine = create_async_engine(settings.database_url, pool_pre_ping=True, hide_parameters=True)
    http_client = httpx.AsyncClient()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await http_client.aclose()
        await engine.dispose()

    app = FastAPI(
        title="jobs-analyzer-api",
        version="0.1.0",
        description=API_DESCRIPTION,
        openapi_tags=OPENAPI_TAGS,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = async_sessionmaker(engine, expire_on_commit=False)
    app.state.ai = AIAnalyzer(settings, http_client)

    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_methods=["GET", "POST", "PATCH"],
            allow_headers=["Content-Type", "X-API-Key"],
        )

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
        # Type and route only: exception messages can carry job data or connection details
        logger.error("Unhandled %s on %s %s", type(exc).__name__, request.method, request.url.path)
        return JSONResponse(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, content={"detail": "Internal error"})

    app.include_router(health.router)
    app.include_router(analyze.router)
    app.include_router(jobs.router)
    return app
