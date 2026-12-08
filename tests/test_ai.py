import json
import logging

import httpx
import pytest

from app.config import Settings
from app.core.ai import NO_SALARY, SYSTEM_PROMPT, AIAnalyzer, AIJob, build_user_prompt, parse_ai_response

SECRET = "sk-or-test-secret-value"
JOB = AIJob(title="Dev React", company="Acme", location="Brazil", salary=None, description="React")
GOOD_ANSWER = "COMPANY: Acme builds apps.\nROLE: Ship React features.\nFIT: Strong match.\nFLAGS: None."


def make_settings(key: str | None = SECRET) -> Settings:
    return Settings(database_url="postgresql+psycopg://x@localhost/x", api_key="k" * 32, openrouter_api_key=key)


def make_analyzer(handler: httpx.MockTransport, key: str | None = SECRET) -> AIAnalyzer:
    return AIAnalyzer(make_settings(key), httpx.AsyncClient(transport=handler))


def chat_response(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_parse_structured_answer() -> None:
    analysis = parse_ai_response(GOOD_ANSWER)
    assert (analysis.company, analysis.role, analysis.fit, analysis.flags) == (
        "Acme builds apps.",
        "Ship React features.",
        "Strong match.",
        "None.",
    )
    assert analysis.raw == GOOD_ANSWER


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
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers["Authorization"]
        captured["body"] = json.loads(request.content)
        return chat_response(GOOD_ANSWER)

    result = await make_analyzer(httpx.MockTransport(handler)).analyze_one(JOB)
    assert result is not None
    assert result.fit == "Strong match."
    body = captured["body"]
    assert isinstance(body, dict)
    assert captured["auth"] == f"Bearer {SECRET}"
    assert body["model"] == "google/gemini-2.5-flash-lite"
    assert body["max_tokens"] == 400
    assert body["temperature"] == 0.3
    assert body["messages"][0] == {"role": "system", "content": SYSTEM_PROMPT}


async def test_no_key_skips_without_calling() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("must not call OpenRouter")

    assert await make_analyzer(httpx.MockTransport(handler), key=None).analyze_top([JOB, JOB]) == [None, None]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404, json={"error": "model not found"}),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, content=b"not json"),
        httpx.Response(200, json={"choices": [{"message": {"content": ""}}]}),
    ],
)
async def test_failures_return_none(response: httpx.Response) -> None:
    analyzer = make_analyzer(httpx.MockTransport(lambda _: response))
    assert await analyzer.analyze_one(JOB) is None


async def test_timeout_returns_none_and_never_logs_secret(caplog: pytest.LogCaptureFixture) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with caplog.at_level(logging.DEBUG):
        assert await make_analyzer(httpx.MockTransport(handler)).analyze_one(JOB) is None
    assert "timed out" in caplog.text
    assert SECRET not in caplog.text


async def test_analyze_top_keeps_order_and_isolates_failures() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if b"Title: bad" in request.content:
            return httpx.Response(500)
        return chat_response(GOOD_ANSWER)

    jobs = [JOB, AIJob("bad", "X", "Brazil", None, "React"), JOB]
    results = await make_analyzer(httpx.MockTransport(handler)).analyze_top(jobs)
    assert [r is not None for r in results] == [True, False, True]
