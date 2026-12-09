from typing import Any

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import Settings


def engine_options(settings: Settings) -> dict[str, Any]:
    connect_args: dict[str, Any] = {
        "connect_timeout": 10,
        # psycopg prepares repeated statements, which breaks behind PgBouncer in transaction mode (Neon's pooler)
        "prepare_threshold": None,
    }
    if settings.database_sslmode:
        connect_args["sslmode"] = settings.database_sslmode

    # hide_parameters keeps job data out of SQLAlchemy error messages
    options: dict[str, Any] = {"hide_parameters": True, "connect_args": connect_args}
    if settings.database_null_pool:
        # On Lambda the external pooler does the pooling; a local pool would go stale while the function is frozen
        options["poolclass"] = NullPool
    else:
        options["pool_pre_ping"] = True
    return options


def build_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(settings.database_url, **engine_options(settings))
