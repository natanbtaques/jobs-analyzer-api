import asyncio
import json
import logging
import time

import httpx
import pytest

from app.core.ai import NO_SALARY, SYSTEM_PROMPT, AIAnalyzer, build_user_prompt, parse_ai_response
from app.core.domain import JobPosting
from tests.helpers import AI_ANSWER, Handler, chat_response, make_ai, make_settings

SECRET = "sk-or-test-secret-value"
JOB = JobPosting(title="Dev React", company="Acme", location="Brazil", description="React")


async def analyze(handler: Handler, key: str | None = SECRET) -> list[object]:
    return await make_ai(make_settings(openrouter_key=key), handler).analyze_top([JOB])  # type: ignore[return-value]


def test_parse_structured_answer() -> None:
    analysis = parse_ai_response(AI_ANSWER)
    assert (analysis.company, analysis.role, analysis.fit, analysis.flags) == (
        "Acme builds apps.",
        "Ship features.",
        "Strong match.",
        "None.",
    )
    assert analysis.raw == AI_ANSWER


def test_parse_fallback_keeps_first_500_chars_in_company() -> None:
    raw = "unstructured " * 100
    analysis = parse_ai_response(raw)
    assert analysis.company == raw[:500]
    assert (analysis.role, analysis.fit, analysis.flags) == ("", "", "")


def test_user_prompt_defaults_salary() -> None:
    prompt = build_user_prompt(JOB)
    assert f"Salary: {NO_SALARY}" in prompt
    assert prompt.startswith("Title: Dev React\nCompany: Acme\nLocation: Brazil\n")


async def test_sends_expected_request() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return chat_response()

    [result] = await analyze(handler)
    assert result is not None
    body = json.loads(requests[0].content)
    assert requests[0].headers["Authorization"] == f"Bearer {SECRET}"
    assert str(requests[0].url) == "https://openrouter.ai/api/v1/chat/completions"
    assert (body["model"], body["max_tokens"], body["temperature"]) == ("meta/muse-ember-1.1:free", 400 + 1700, 0.3)
    assert body["reasoning"] == {"effort": "low"}
    assert body["messages"][0] == {"role": "system", "content": SYSTEM_PROMPT}
    assert result.model == "meta/muse-ember-1.1:free"


async def test_no_key_skips_without_calling() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("must not call OpenRouter")

    assert await analyze(handler, key=None) == [None]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404, json={"error": "model not found"}),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, content=b"not json"),
        chat_response(""),
    ],
)
async def test_failures_return_none(response: httpx.Response) -> None:
    assert await analyze(lambda _: response) == [None]


async def test_timeout_returns_none_and_never_logs_secret(caplog: pytest.LogCaptureFixture) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with caplog.at_level(logging.DEBUG):
        assert await analyze(handler) == [None]
    assert "timed out" in caplog.text
    assert SECRET not in caplog.text


async def test_analyze_top_keeps_order_and_isolates_failures() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500) if b"Title: bad" in request.content else chat_response()

    jobs = [JOB, JobPosting("bad", "X", "Brazil", "React"), JOB]
    results = await make_ai(make_settings(), handler).analyze_top(jobs)
    assert [r is not None for r in results] == [True, False, True]


async def test_runs_at_most_five_calls_at_once() -> None:
    in_flight = peak = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.02)
        in_flight -= 1
        return chat_response()

    results = await make_ai(make_settings(), handler).analyze_top([JOB] * 8)
    assert all(results)
    assert peak == 5


async def test_a_hanging_call_times_out_without_holding_the_others() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        if b"Title: slow" in request.content:
            await asyncio.sleep(10)
        return chat_response()

    jobs = [JOB, JobPosting("slow", "X", "Brazil", "React"), JOB]
    started = time.perf_counter()
    results = await make_ai(make_settings(ai_timeout_ms=100), handler).analyze_top(jobs)
    assert [r is not None for r in results] == [True, False, True]
    assert time.perf_counter() - started < 1


GEMINI_SECRET = "gemini-test-secret-value"


def fallback_ai(handler: Handler, **extra: object) -> AIAnalyzer:
    settings = make_settings(openrouter_key=SECRET, gemini_key=GEMINI_SECRET, ai_retry_delay_ms=0, **extra)
    return make_ai(settings, handler)


@pytest.mark.parametrize("openrouter_status", [402, 404, 429, 500])
async def test_falls_back_to_gemini_when_openrouter_fails(openrouter_status: int) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.host)
        if request.url.host == "openrouter.ai":
            return httpx.Response(openrouter_status)
        assert request.headers["Authorization"] == f"Bearer {GEMINI_SECRET}"
        body = json.loads(request.content)
        assert (body["model"], body["max_tokens"]) == ("gemini-3.5-flash-lite", 400)
        assert "reasoning" not in body
        return chat_response()

    [result] = await fallback_ai(handler).analyze_top([JOB])
    assert result is not None
    assert result.model == "gemini-3.5-flash-lite"
    assert calls == ["openrouter.ai", "generativelanguage.googleapis.com"]


async def test_gemini_retries_a_busy_answer() -> None:
    gemini_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal gemini_calls
        if request.url.host == "openrouter.ai":
            return httpx.Response(429)
        gemini_calls += 1
        return httpx.Response(503) if gemini_calls == 1 else chat_response()

    [result] = await fallback_ai(handler).analyze_top([JOB])
    assert result is not None
    assert gemini_calls == 2


async def test_all_providers_failing_returns_none_without_leaking_keys(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        results = await fallback_ai(lambda _: httpx.Response(503)).analyze_top([JOB])
    assert results == [None]
    assert "Gemini returned HTTP 503" in caplog.text
    assert SECRET not in caplog.text
    assert GEMINI_SECRET not in caplog.text


async def test_gemini_alone_is_enough() -> None:
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return chat_response()

    settings = make_settings(openrouter_key=None, gemini_key=GEMINI_SECRET)
    assert settings.ai_enabled
    [result] = await make_ai(settings, handler).analyze_top([JOB])
    assert result is not None
    assert hosts == ["generativelanguage.googleapis.com"]


async def test_one_deadline_covers_the_whole_chain() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.08)
        return httpx.Response(503)

    started = time.perf_counter()
    results = await fallback_ai(handler, ai_timeout_ms=150, gemini_max_attempts=5).analyze_top([JOB])
    assert results == [None]
    assert time.perf_counter() - started < 0.5
