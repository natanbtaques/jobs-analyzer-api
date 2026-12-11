from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from app.config import Settings
from app.core.ai import AIAnalyzer

TEST_API_KEY = "test-api-key-0123456789abcdef"
AI_ANSWER = "COMPANY: Acme builds apps.\nROLE: Ship features.\nFIT: Strong match.\nFLAGS: None."
Handler = Callable[[httpx.Request], httpx.Response | Awaitable[httpx.Response]]


def make_settings(
    database_url: str = "postgresql+psycopg://u:p@127.0.0.1:1/db",
    openrouter_key: str | None = "sk-test",
    gemini_key: str | None = None,
    **extra: Any,
) -> Settings:
    return Settings(
        database_url=database_url,
        api_key=TEST_API_KEY,
        openrouter_api_key=openrouter_key,
        gemini_api_key=gemini_key,
        **extra,
    )


def chat_response(content: str = AI_ANSWER) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def make_ai(settings: Settings, handler: Handler) -> AIAnalyzer:
    return AIAnalyzer(settings, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
