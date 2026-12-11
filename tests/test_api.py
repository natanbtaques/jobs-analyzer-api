import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.main import create_app
from tests.conftest import FakeOpenRouter
from tests.helpers import make_ai, make_settings

PLENO_JOB: dict[str, Any] = {
    "title": "Desenvolvedor Front-end Pleno (React)",
    "company": "Acme Tecnologia",
    "location": "São Paulo, SP, Brazil",
    "description": "Vaga 100% remoto. React, TypeScript, Next.js e testes com Jest. Redux, Tailwind e Storybook.",
    "salary": "R$ 8.000",
    "url": "https://www.linkedin.com/jobs/view/123",
}
HYBRID_JOB: dict[str, Any] = {
    "title": "Frontend Developer React - Híbrido",
    "company": "Varejo SA",
    "location": "São Paulo, SP",
    "description": "React, TypeScript, JavaScript.",
}


def pleno(n: int, **extra: Any) -> dict[str, Any]:
    return {**PLENO_JOB, "company": f"Company {n}", "url": f"https://example.com/jobs/{n}", **extra}


async def test_health(client: httpx.AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok", "ai_enabled": True}


async def test_health_reports_database_down() -> None:
    transport = httpx.ASGITransport(app=create_app(make_settings()))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        response = await http.get("/health")
    assert response.status_code == 503
    assert response.json()["db"] == "error"


async def test_analyze_scores_stores_and_runs_ai(
    client: httpx.AsyncClient, auth: dict[str, str], fake_openrouter: FakeOpenRouter
) -> None:
    response = await client.post("/api/analyze", json=PLENO_JOB, headers=auth)
    assert response.status_code == 201
    body = response.json()
    assert body["duplicate"] is False
    assert body["market"] == "brazil"
    assert body["qualified"] is True
    assert body["score"] >= 150
    assert body["status"] == "new"
    assert {"rule": "seniority", "points": 60, "reason": "pleno/mid-level"} in body["breakdown"]["adjustments"]
    assert any(k["keyword"] == "Next.js" for k in body["breakdown"]["keywords"])
    assert body["ai_analysis"] == {
        "company": "Acme builds apps.",
        "role": "Ship features.",
        "fit": "Strong match.",
        "flags": "None.",
        "model": "meta/muse-ember-1.1:free",
    }
    assert fake_openrouter.calls == 1


async def test_duplicate_by_url_returns_stored_without_ai(
    client: httpx.AsyncClient, auth: dict[str, str], fake_openrouter: FakeOpenRouter
) -> None:
    first = (await client.post("/api/analyze", json=PLENO_JOB, headers=auth)).json()
    again = await client.post("/api/analyze", json={**PLENO_JOB, "title": "Changed title"}, headers=auth)
    assert again.status_code == 200
    assert again.json()["duplicate"] is True
    assert again.json()["id"] == first["id"]
    assert again.json()["title"] == PLENO_JOB["title"]
    assert fake_openrouter.calls == 1


async def test_duplicate_by_title_and_company_without_url(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    job = {k: v for k, v in PLENO_JOB.items() if k != "url"}
    first = (await client.post("/api/analyze", json=job, headers=auth)).json()
    upper = {**job, "title": job["title"].upper(), "company": f"  {job['company']} "}
    again = (await client.post("/api/analyze", json=upper, headers=auth)).json()
    assert again["duplicate"] is True
    assert again["id"] == first["id"]


async def test_rejected_job_is_stored_without_ai(
    client: httpx.AsyncClient, auth: dict[str, str], fake_openrouter: FakeOpenRouter
) -> None:
    body = (await client.post("/api/analyze", json=HYBRID_JOB, headers=auth)).json()
    assert body["qualified"] is False
    assert body["rejection_reason"] == "below_min_score"
    assert {"rule": "work_modality", "points": -300, "reason": "hybrid (excluded)"} in body["breakdown"]["adjustments"]
    assert body["ai_analysis"] is None
    assert fake_openrouter.calls == 0


@pytest.mark.parametrize("ai_key", [None])
async def test_without_openrouter_key_returns_score_only(
    client: httpx.AsyncClient, auth: dict[str, str], fake_openrouter: FakeOpenRouter
) -> None:
    response = await client.post("/api/analyze", json=PLENO_JOB, headers=auth)
    assert response.status_code == 201
    assert response.json()["qualified"] is True
    assert response.json()["ai_analysis"] is None
    assert fake_openrouter.calls == 0


async def test_ai_failure_still_returns_score(
    client: httpx.AsyncClient, auth: dict[str, str], fake_openrouter: FakeOpenRouter
) -> None:
    fake_openrouter.status_code = 502
    body = (await client.post("/api/analyze", json=PLENO_JOB, headers=auth)).json()
    assert body["qualified"] is True
    assert body["ai_analysis"] is None


async def test_long_description_is_truncated(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    body = (await client.post("/api/analyze", json={**PLENO_JOB, "description": "x " * 9000}, headers=auth)).json()
    assert len(body["description"]) == 5000


@pytest.mark.parametrize("headers", [{}, {"X-API-Key": "wrong"}])
async def test_api_endpoints_require_api_key(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    assert (await client.get("/api/jobs", headers=headers)).status_code == 401
    assert (await client.get(f"/api/jobs/{uuid.uuid4()}", headers=headers)).status_code == 401
    assert (await client.get("/api/stats", headers=headers)).status_code == 401
    assert (await client.post("/api/analyze", json=PLENO_JOB, headers=headers)).status_code == 401
    assert (await client.post("/api/analyze/batch", json={"jobs": [PLENO_JOB]}, headers=headers)).status_code == 401
    patch = await client.patch(f"/api/jobs/{uuid.uuid4()}", json={"status": "applied"}, headers=headers)
    assert patch.status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        {**PLENO_JOB, "title": "x" * 301},
        {**PLENO_JOB, "company": "   "},
        {**PLENO_JOB, "description": "x" * 20001},
        {**PLENO_JOB, "url": "javascript:alert(1)"},
        {**PLENO_JOB, "url": "ftp://example.com/job"},
        {**PLENO_JOB, "posted_at": "x" * 51},
        {**PLENO_JOB, "url": ""},
        {**PLENO_JOB, "external_id": "1765210000000-0.8123"},
        {**PLENO_JOB, "id": "4012345678"},
        {**PLENO_JOB, "applicants": "25 applicants"},
        {"company": "Acme"},
    ],
)
async def test_invalid_payloads_are_rejected(
    client: httpx.AsyncClient, auth: dict[str, str], payload: dict[str, Any]
) -> None:
    assert (await client.post("/api/analyze", json=payload, headers=auth)).status_code == 422


async def test_external_id_identifies_the_job_across_urls(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    job = {
        **PLENO_JOB,
        "external_id": "4012345678",
        "posted_at": "2026-12-08",
        "url": "https://www.linkedin.com/jobs/view/dev-4012345678?refId=a",
    }
    first = (await client.post("/api/analyze", json=job, headers=auth)).json()
    assert (first["external_id"], first["posted_at"]) == ("4012345678", "2026-12-08")

    moved = {**job, "url": "https://www.linkedin.com/jobs/view/4012345678"}
    again = (await client.post("/api/analyze", json=moved, headers=auth)).json()
    assert again["duplicate"] is True
    assert again["id"] == first["id"]


async def test_batch_size_is_limited(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    too_many = {"jobs": [pleno(n) for n in range(101)]}
    assert (await client.post("/api/analyze/batch", json=too_many, headers=auth)).status_code == 422
    assert (await client.post("/api/analyze/batch", json={"jobs": []}, headers=auth)).status_code == 422


async def test_cors_allows_only_configured_origin(client: httpx.AsyncClient) -> None:
    preflight = {"Access-Control-Request-Method": "POST"}
    allowed = await client.options("/api/analyze", headers={"Origin": "http://localhost:5173", **preflight})
    denied = await client.options("/api/analyze", headers={"Origin": "https://evil.example", **preflight})
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in denied.headers


async def test_batch_runs_ai_only_on_top_five(
    client: httpx.AsyncClient, auth: dict[str, str], fake_openrouter: FakeOpenRouter
) -> None:
    jobs = [pleno(n) for n in range(7)]
    jobs.append(pleno(0))
    jobs.append(HYBRID_JOB)
    jobs.append({**pleno(99), "location": "Austin, TX", "title": "Junior Frontend Engineer"})

    response = await client.post("/api/analyze/batch", json={"jobs": jobs}, headers=auth)
    assert response.status_code == 200
    body = response.json()
    assert body["summary"] == {"received": 10, "new": 9, "duplicates": 1, "qualified": 8, "ai_analyzed": 5}
    assert fake_openrouter.calls == 5
    results = body["results"]
    assert [r["duplicate"] for r in results] == [False] * 7 + [True, False, False]
    assert results[7]["id"] == results[0]["id"]
    assert results[9]["market"] == "international"

    again = (await client.post("/api/analyze/batch", json={"jobs": jobs[:3]}, headers=auth)).json()
    assert again["summary"]["new"] == 0
    assert again["summary"]["duplicates"] == 3
    assert fake_openrouter.calls == 5


async def test_batch_stores_scores_when_ai_times_out(
    app: FastAPI, client: httpx.AsyncClient, auth: dict[str, str], fake_openrouter: FakeOpenRouter
) -> None:
    app.state.ai = make_ai(make_settings(ai_timeout_ms=100), fake_openrouter.handler)
    fake_openrouter.delay_s = 10

    response = await client.post("/api/analyze/batch", json={"jobs": [pleno(1), pleno(2)]}, headers=auth)
    body = response.json()
    assert response.status_code == 200
    assert body["summary"]["qualified"] == 2
    assert body["summary"]["ai_analyzed"] == 0
    assert fake_openrouter.calls == 2

    stored = (await client.get("/api/jobs", headers=auth)).json()["items"]
    assert len(stored) == 2
    assert all(job["score"] > 0 and job["ai_analysis"] is None for job in stored)


async def seed(client: httpx.AsyncClient, auth: dict[str, str]) -> list[dict[str, Any]]:
    jobs = [
        pleno(1),
        pleno(2, description="Remoto. React."),
        {**pleno(3), "location": "Latin America", "title": "Junior React Developer"},
        HYBRID_JOB,
    ]
    response = await client.post("/api/analyze/batch", json={"jobs": jobs}, headers=auth)
    return response.json()["results"]


async def test_list_is_ordered_and_hides_rejected(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    await seed(client, auth)
    body = (await client.get("/api/jobs", headers=auth)).json()
    assert body["total"] == 3
    scores = [item["score"] for item in body["items"]]
    assert scores == sorted(scores, reverse=True)
    assert all(item["qualified"] for item in body["items"])

    with_rejected = (await client.get("/api/jobs", params={"include_rejected": True}, headers=auth)).json()
    assert with_rejected["total"] == 4


async def test_list_filters_and_pagination(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    results = await seed(client, auth)
    intl = (await client.get("/api/jobs", params={"market": "international"}, headers=auth)).json()
    assert [i["market"] for i in intl["items"]] == ["international"]

    top_score = max(r["score"] for r in results)
    high = (await client.get("/api/jobs", params={"min_score": top_score}, headers=auth)).json()
    assert high["total"] == 1

    page = (await client.get("/api/jobs", params={"limit": 1, "offset": 1}, headers=auth)).json()
    assert (page["total"], page["limit"], page["offset"], len(page["items"])) == (3, 1, 1, 1)

    await client.patch(f"/api/jobs/{results[0]['id']}", json={"status": "applied"}, headers=auth)
    applied = (await client.get("/api/jobs", params={"status": "applied"}, headers=auth)).json()
    assert [i["id"] for i in applied["items"]] == [results[0]["id"]]


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"market": "mars"}, {"status": "done"}, {"sort": "random"}],
)
async def test_list_rejects_invalid_params(
    client: httpx.AsyncClient, auth: dict[str, str], params: dict[str, Any]
) -> None:
    assert (await client.get("/api/jobs", params=params, headers=auth)).status_code == 422


async def test_sort_recent_lists_newest_first(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    first = (await client.post("/api/analyze", json=pleno(1), headers=auth)).json()
    second = (await client.post("/api/analyze", json=pleno(2, description="Remoto. React."), headers=auth)).json()
    assert first["score"] > second["score"]

    by_score = (await client.get("/api/jobs", headers=auth)).json()
    assert [i["id"] for i in by_score["items"]] == [first["id"], second["id"]]
    recent = (await client.get("/api/jobs", params={"sort": "recent"}, headers=auth)).json()
    assert [i["id"] for i in recent["items"]] == [second["id"], first["id"]]


async def test_get_one_job(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    created = (await client.post("/api/analyze", json=PLENO_JOB, headers=auth)).json()
    response = await client.get(f"/api/jobs/{created['id']}", headers=auth)
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == created["id"]
    assert body["breakdown"]["keywords"]
    assert "duplicate" not in body

    assert (await client.get(f"/api/jobs/{uuid.uuid4()}", headers=auth)).status_code == 404
    assert (await client.get("/api/jobs/123", headers=auth)).status_code == 422


async def test_stats_on_empty_database(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    body = (await client.get("/api/stats", headers=auth)).json()
    assert body == {
        "total": 0,
        "qualified": 0,
        "ai_analyzed": 0,
        "by_status": {"new": 0, "applied": 0, "ignored": 0},
        "by_market": {"brazil": 0, "international": 0},
        "rejected_by_reason": {"no_keywords": 0, "below_min_score": 0},
        "per_week": [],
    }


async def test_stats_counts_jobs(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    results = await seed(client, auth)
    await client.patch(f"/api/jobs/{results[0]['id']}", json={"status": "applied"}, headers=auth)

    body = (await client.get("/api/stats", headers=auth)).json()
    assert (body["total"], body["qualified"], body["ai_analyzed"]) == (4, 3, 3)
    assert body["by_status"] == {"new": 2, "applied": 1, "ignored": 0}
    assert body["by_market"] == {"brazil": 2, "international": 1}
    assert body["rejected_by_reason"] == {"no_keywords": 0, "below_min_score": 1}
    today = datetime.now(UTC).date()
    monday = (today - timedelta(days=today.weekday())).isoformat()
    assert body["per_week"] == [{"week": monday, "received": 4, "qualified": 3}]


@pytest.mark.parametrize("weeks", [0, 53])
async def test_stats_rejects_invalid_weeks(client: httpx.AsyncClient, auth: dict[str, str], weeks: int) -> None:
    assert (await client.get("/api/stats", params={"weeks": weeks}, headers=auth)).status_code == 422


async def test_patch_updates_status(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    created = (await client.post("/api/analyze", json=PLENO_JOB, headers=auth)).json()
    response = await client.patch(f"/api/jobs/{created['id']}", json={"status": "ignored"}, headers=auth)
    assert response.status_code == 200
    assert response.json()["status"] == "ignored"
    assert response.json()["updated_at"] >= created["updated_at"]


async def test_patch_validation_and_not_found(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    missing = await client.patch(f"/api/jobs/{uuid.uuid4()}", json={"status": "applied"}, headers=auth)
    assert missing.status_code == 404
    bad_status = await client.patch(f"/api/jobs/{uuid.uuid4()}", json={"status": "hired"}, headers=auth)
    assert bad_status.status_code == 422
    bad_id = await client.patch("/api/jobs/123", json={"status": "applied"}, headers=auth)
    assert bad_id.status_code == 422


async def test_unhandled_errors_do_not_leak_details(app: FastAPI, auth: dict[str, str]) -> None:
    class Boom:
        enabled = True
        model = "m"

        async def analyze_top(self, jobs: object) -> list[None]:
            raise RuntimeError("secret connection string postgres://user:pass@host")

    app.state.ai = Boom()
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        response = await http.post("/api/analyze", json=PLENO_JOB, headers=auth)
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal error"}
