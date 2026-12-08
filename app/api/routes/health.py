import logging

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.schemas import HealthOut

router = APIRouter(tags=["health"])
logger = logging.getLogger(__name__)


@router.get(
    "/health",
    summary="Check the API and its database",
    responses={503: {"model": HealthOut, "description": "The database is unreachable"}},
)
async def health(request: Request, response: Response) -> HealthOut:
    try:
        async with request.app.state.session_factory() as session:
            await session.execute(text("SELECT 1"))
        db_ok = True
    except (SQLAlchemyError, OSError) as exc:
        logger.error("Health check: database unavailable (%s)", type(exc).__name__)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        db_ok = False
    return HealthOut(
        status="ok" if db_ok else "degraded",
        db="ok" if db_ok else "error",
        ai_enabled=request.app.state.settings.ai_enabled,
    )
