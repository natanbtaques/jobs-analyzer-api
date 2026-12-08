import asyncio
import sys
from asyncio import AbstractEventLoop
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import text

from app.config import Settings
from app.core.ai import AIAnalyzer
from app.main import create_app

ROOT = Path(__file__).resolve().parent.parent
TEST_API_KEY = "test-api-key-0123456789abcdef"
AI_ANSWER = "COMPANY: Acme builds apps.\nROLE: Ship features.\nFIT: Strong match.\nFLAGS: None."


class TestEnv(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")
    test_database_url: str | None = None


LoopFactories = dict[str, Callable[[], AbstractEventLoop]]


def pytest_asyncio_loop_factories(config: pytest.Config, item: pytest.Item) -> LoopFactories:
    # psycopg's async mode does not support the Proactor loop that Windows uses by default
    if sys.platform == "win32":
        return {"selector": asyncio.SelectorEventLoop}
    return {"default": asyncio.new_event_loop}


@pytest.fixture(scope="session")
def test_database_url() -> str:
    url = TestEnv().test_database_url
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set (start the DB with `docker compose up -d db`)")
    return url


@pytest.fixture(scope="session")
def migrated_database(test_database_url: str) -> str:
    # No ini file: alembic's fileConfig would disable the app loggers that caplog relies on
    config = Config()
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", test_database_url)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    return test_database_url


class FakeOpenRouter:
    def __init__(self) -> None:
        self.calls = 0
        self.status_code = 200

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        if self.status_code != 200:
            return httpx.Response(self.status_code)
        return httpx.Response(200, json={"choices": [{"message": {"content": AI_ANSWER}}]})


@pytest.fixture
def fake_openrouter() -> FakeOpenRouter:
    return FakeOpenRouter()


def make_settings(database_url: str, openrouter_key: str | None) -> Settings:
    return Settings(
        database_url=database_url,
        api_key=TEST_API_KEY,
        openrouter_api_key=openrouter_key,
        cors_origins="http://localhost:5173",
    )


@pytest.fixture
def ai_key() -> str | None:
    return "sk-or-test"


@pytest.fixture
async def app(migrated_database: str, fake_openrouter: FakeOpenRouter, ai_key: str | None) -> AsyncIterator[FastAPI]:
    settings = make_settings(migrated_database, ai_key)
    application = create_app(settings)
    transport = httpx.MockTransport(fake_openrouter.handler)
    application.state.ai = AIAnalyzer(settings, httpx.AsyncClient(transport=transport))
    async with application.state.engine.begin() as connection:
        await connection.execute(text("TRUNCATE jobs"))
    yield application
    await application.state.engine.dispose()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        yield http


@pytest.fixture
def auth() -> Iterator[dict[str, str]]:
    yield {"X-API-Key": TEST_API_KEY}
