from collections.abc import Sequence

import httpx

from app.config import Settings
from app.core.ai import AIAnalyzer
from app.core.analyzer import JobInput, NewJob, analyze_batch, select_for_ai
from app.core.dedup import dedup_key

GOOD_ANSWER = "COMPANY: A.\nROLE: B.\nFIT: C.\nFLAGS: D."


class FakeRepository:
    def __init__(self) -> None:
        self.rows: dict[str, NewJob] = {}

    async def find_by_dedup_keys(self, keys: Sequence[str]) -> dict[str, NewJob]:
        return {k: self.rows[k] for k in keys if k in self.rows}

    async def insert_if_absent(self, job: NewJob) -> tuple[NewJob, bool]:
        if job.dedup_key in self.rows:
            return self.rows[job.dedup_key], False
        self.rows[job.dedup_key] = job
        return job, True


def make_settings(**overrides: object) -> Settings:
    return Settings(
        database_url="postgresql+psycopg://x@localhost/x",
        api_key="k" * 32,
        openrouter_api_key="sk-test",
        **overrides,  # type: ignore[arg-type]
    )


def make_ai(settings: Settings, calls: list[str]) -> AIAnalyzer:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.content.decode())
        return httpx.Response(200, json={"choices": [{"message": {"content": GOOD_ANSWER}}]})

    return AIAnalyzer(settings, httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def pleno_job(n: int, location: str = "Brazil") -> JobInput:
    return JobInput(
        title=f"Desenvolvedor Front-end Pleno {n}",
        company=f"Company {n}",
        location=location,
        description="Remoto. React, TypeScript, Next.js." + " Jest." * (n % 3),
        url=f"https://example.com/jobs/{n}",
    )


def test_dedup_key_prefers_url_and_normalizes() -> None:
    assert dedup_key("https://Example.com/jobs/1/#top", "A", "B") == dedup_key("https://example.com/jobs/1", "X", "Y")
    assert dedup_key(None, "  Dev  React ", "ACME") == dedup_key("", "dev react", "acme")
    assert dedup_key("https://example.com/jobs/1?id=1", "A", "B") != dedup_key("https://example.com/jobs/1", "A", "B")


async def test_batch_scores_dedups_and_runs_ai_on_top_n() -> None:
    settings = make_settings()
    calls: list[str] = []
    repo = FakeRepository()
    jobs = [pleno_job(n) for n in range(8)]
    jobs.append(pleno_job(0))  # duplicate inside the batch
    jobs.append(JobInput(title="Gerente Comercial", company="Loja", location="Brazil", description="Vendas."))

    result = await analyze_batch(jobs, repo, make_ai(settings, calls), settings)

    assert result.summary.received == 10
    assert result.summary.new == 9
    assert result.summary.duplicates == 1
    assert result.summary.qualified == 8
    assert result.summary.ai_analyzed == 5
    assert len(calls) == 5
    assert [o.duplicate for o in result.outcomes] == [False] * 8 + [True, False]
    assert result.outcomes[8].job is result.outcomes[0].job
    rejected = result.outcomes[9].job
    assert isinstance(rejected, NewJob)
    assert rejected.rejection_reason == "no_keywords"
    assert rejected.ai_analysis is None


async def test_second_batch_returns_stored_jobs_without_ai() -> None:
    settings = make_settings()
    repo = FakeRepository()
    await analyze_batch([pleno_job(1)], repo, make_ai(settings, []), settings)

    calls: list[str] = []
    result = await analyze_batch([pleno_job(1)], repo, make_ai(settings, calls), settings)
    assert result.outcomes[0].duplicate
    assert result.summary.new == 0
    assert calls == []


def test_select_for_ai_takes_top_per_market_then_overall() -> None:
    settings = make_settings(max_brazil_jobs=2, max_abroad_jobs=1, ai_top_n=3)

    def new_job(score: int, market: str, qualified: bool = True) -> NewJob:
        return NewJob(
            dedup_key=f"{market}{score}",
            url=None,
            title="t",
            company="c",
            location="l",
            salary=None,
            description="d",
            market=market,  # type: ignore[arg-type]
            score=score,
            qualified=qualified,
            rejection_reason=None,
            track="frontend",
            frontend_score=0,
            backend_score=0,
            breakdown={},
        )

    jobs = [
        new_job(100, "brazil"),
        new_job(90, "brazil"),
        new_job(80, "brazil"),
        new_job(95, "international"),
        new_job(85, "international"),
        new_job(500, "brazil", qualified=False),
    ]
    assert [j.dedup_key for j in select_for_ai(jobs, settings)] == ["brazil100", "international95", "brazil90"]


async def test_description_is_truncated_before_scoring() -> None:
    settings = make_settings()
    repo = FakeRepository()
    job = JobInput(title="Dev React", company="X", location="Brazil", description="a" * 6000 + " Next.js")
    result = await analyze_batch([job], repo, make_ai(settings, []), settings)
    stored = result.outcomes[0].job
    assert len(stored.description) == 5000
    assert "Next.js" not in [k["keyword"] for k in stored.breakdown["keywords"]]
