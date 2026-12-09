import pytest
from sqlalchemy.pool import NullPool

from app.config import normalize_database_url
from app.db.engine import build_engine, engine_options
from tests.helpers import make_settings

NEON = "ep-cool-name-123-pooler.us-east-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+psycopg"])
def test_database_url_uses_the_psycopg_driver(scheme: str) -> None:
    url = f"{scheme}://user:pass@{NEON}"
    assert normalize_database_url(url) == f"postgresql+psycopg://user:pass@{NEON}"
    assert make_settings(database_url=url).database_url == f"postgresql+psycopg://user:pass@{NEON}"


def test_lambda_engine_uses_null_pool_and_requires_ssl() -> None:
    settings = make_settings(
        database_url=f"postgresql://u:p@{NEON}", database_null_pool=True, database_sslmode="require"
    )
    options = engine_options(settings)
    assert options["poolclass"] is NullPool
    assert options["connect_args"] == {"connect_timeout": 10, "prepare_threshold": None, "sslmode": "require"}
    assert isinstance(build_engine(settings).pool, NullPool)


def test_local_engine_keeps_a_pool_with_pre_ping() -> None:
    options = engine_options(make_settings())
    assert "poolclass" not in options
    assert options["pool_pre_ping"] is True
    assert "sslmode" not in options["connect_args"]


def test_invalid_sslmode_is_rejected() -> None:
    with pytest.raises(ValueError, match="database_sslmode"):
        make_settings(database_sslmode="always")
