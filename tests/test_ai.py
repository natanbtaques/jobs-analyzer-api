import asyncio
import json
import logging
import time

import httpx
import pytest

from app.core.ai import NO_SALARY, SYSTEM_PROMPT, build_user_prompt, parse_ai_response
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
    assert (body["model"], body["max_tokens"], body["temperature"]) == ("google/gemini-2.5-flash-lite", 400, 0.3)
    assert body["messages"][0] == {"role": "system", "content": SYSTEM_PROMPT}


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
