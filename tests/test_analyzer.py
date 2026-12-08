from collections.abc import Sequence

import httpx

from app.config import Settings
from app.core.ai import AIAnalyzer
from app.core.analyzer import NewJob, analyze_batch, select_for_ai
from app.core.dedup import dedup_key
from app.core.domain import JobPosting, Market
from tests.helpers import chat_response, make_settings
from tests.helpers import make_ai as make_ai_with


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


def make_ai(settings: Settings, calls: list[str]) -> AIAnalyzer:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.content.decode())
        return chat_response()

    return make_ai_with(settings, handler)


def pleno_job(n: int, location: str = "Brazil") -> JobPosting:
    return JobPosting(
        title=f"Desenvolvedor Front-end Pleno {n}",
        company=f"Company {n}",
        location=location,
        description="Remoto. React, TypeScript, Next.js." + " Jest." * (n % 3),
        url=f"https://example.com/jobs/{n}",
    )


def key(title: str = "A", company: str = "B", url: str | None = None, external_id: str | None = None) -> str:
    return dedup_key(JobPosting(title, company, "", "", url=url, external_id=external_id))


def test_dedup_key_priority_is_external_id_then_url_then_title_company() -> None:
    assert key(external_id="42", url="https://a.com/1") == key("X", "Y", external_id="42", url="https://b.com/2")
    assert key(url="https://Example.com/jobs/1/#top") == key("X", "Y", url="https://example.com/jobs/1")
    assert key("  Dev  React ", "ACME") == key("dev react", "acme")


def test_dedup_key_drops_linkedin_tracking_query_only() -> None:
    linkedin = "https://br.linkedin.com/jobs/view/dev-react-4012345678"
    assert key(url=f"{linkedin}?refId=abc&trackingId=x%3D%3D&position=3") == key(url=linkedin)
    assert key(url="https://indeed.com/viewjob?jk=1") != key(url="https://indeed.com/viewjob?jk=2")


async def test_batch_scores_dedups_and_runs_ai_on_top_n() -> None:
    settings = make_settings()
    calls: list[str] = []
    repo = FakeRepository()
    jobs = [pleno_job(n) for n in range(8)]
    jobs.append(pleno_job(0))
    jobs.append(JobPosting(title="Gerente Comercial", company="Loja", location="Brazil", description="Vendas."))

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

    def new_job(score: int, market: Market, qualified: bool = True) -> NewJob:
        return NewJob(
            dedup_key=f"{market}{score}",
            url=None,
            title="t",
            company="c",
            location="l",
            salary=None,
            description="d",
            market=market,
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
    job = JobPosting(title="Dev React", company="X", location="Brazil", description="a" * 6000 + " Next.js")
    result = await analyze_batch([job], repo, make_ai(settings, []), settings)
    stored = result.outcomes[0].job
    assert len(stored.description) == 5000
    assert "Next.js" not in [k["keyword"] for k in stored.breakdown["keywords"]]
