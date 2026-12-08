"""Analysis pipeline: dedup -> score -> pick the top jobs -> AI.

Mirrors processDataset in jobs-scraper-ai/api/collect.ts: jobs already stored are skipped, new jobs are
scored per market, the top N of each market are kept, and the top `ai_top_n` overall get AI analysis.
Storage goes through the JobRepository protocol, so this module has no SQL.
"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

from app.config import Settings
from app.core.ai import AIAnalyzer, AIJob
from app.core.dedup import dedup_key
from app.core.scoring.engine import JobText, ScoreResult, score_job
from app.core.scoring.market import detect_market
from app.core.scoring.rules import Market


@dataclass(frozen=True, slots=True)
class JobInput:
    title: str
    company: str
    location: str
    description: str
    salary: str | None = None
    url: str | None = None


@dataclass(slots=True)
class NewJob:
    dedup_key: str
    url: str | None
    title: str
    company: str
    location: str
    salary: str | None
    description: str
    market: Market
    score: int
    qualified: bool
    rejection_reason: str | None
    track: str
    frontend_score: int
    backend_score: int
    breakdown: dict[str, Any]
    ai_analysis: dict[str, str] | None = None


@dataclass(frozen=True, slots=True)
class Outcome[T]:
    job: T
    duplicate: bool


@dataclass(slots=True)
class BatchSummary:
    received: int = 0
    new: int = 0
    duplicates: int = 0
    qualified: int = 0
    ai_analyzed: int = 0


@dataclass(slots=True)
class BatchResult[T]:
    outcomes: list[Outcome[T]] = field(default_factory=list)
    summary: BatchSummary = field(default_factory=BatchSummary)


class JobRepository[T](Protocol):
    async def find_by_dedup_keys(self, keys: Sequence[str]) -> dict[str, T]: ...

    async def insert_if_absent(self, job: NewJob) -> tuple[T, bool]:
        """Insert unless the dedup_key exists; returns (stored job, inserted)."""
        ...


def build_breakdown(result: ScoreResult) -> dict[str, Any]:
    return {
        "keywords": [asdict(m) for m in result.keywords],
        "adjustments": [asdict(a) for a in result.adjustments],
    }


def score_new_job(job: JobInput, key: str, settings: Settings) -> NewJob:
    description = job.description[: settings.description_max_chars]
    market = detect_market(job.location)
    result = score_job(JobText(job.title, job.company, job.location, description), market)
    return NewJob(
        dedup_key=key,
        url=job.url,
        title=job.title,
        company=job.company,
        location=job.location,
        salary=job.salary,
        description=description,
        market=market,
        score=result.score,
        qualified=result.qualified,
        rejection_reason=result.rejection_reason,
        track=result.track,
        frontend_score=result.frontend_score,
        backend_score=result.backend_score,
        breakdown=build_breakdown(result),
    )


def select_for_ai(jobs: Sequence[NewJob], settings: Settings) -> list[NewJob]:
    """Top N per market, then the top `ai_top_n` overall (stable sort, Brazil first on ties, like collect.ts)."""

    def top(market: Market, limit: int) -> list[NewJob]:
        in_market = [j for j in jobs if j.qualified and j.market == market]
        return sorted(in_market, key=lambda j: j.score, reverse=True)[:limit]

    candidates = [*top("brazil", settings.max_brazil_jobs), *top("international", settings.max_abroad_jobs)]
    return sorted(candidates, key=lambda j: j.score, reverse=True)[: settings.ai_top_n]


async def analyze_batch[T](
    jobs: Sequence[JobInput],
    repository: JobRepository[T],
    ai: AIAnalyzer,
    settings: Settings,
) -> BatchResult[T]:
    summary = BatchSummary(received=len(jobs))
    keys = [dedup_key(j.url, j.title, j.company) for j in jobs]
    existing = await repository.find_by_dedup_keys(sorted(set(keys)))

    # First occurrence of each new key in the batch is scored; later ones become duplicates of it
    new_jobs: dict[str, NewJob] = {}
    for job, key in zip(jobs, keys, strict=True):
        if key not in existing and key not in new_jobs:
            new_jobs[key] = score_new_job(job, key, settings)

    for_ai = select_for_ai(list(new_jobs.values()), settings)
    analyses = await ai.analyze_top([AIJob(j.title, j.company, j.location, j.salary, j.description) for j in for_ai])
    for job, analysis in zip(for_ai, analyses, strict=True):
        if analysis is not None:
            job.ai_analysis = analysis.to_dict(ai.model)

    stored: dict[str, Outcome[T]] = {key: Outcome(job, duplicate=True) for key, job in existing.items()}
    for key, new_job in new_jobs.items():
        record, inserted = await repository.insert_if_absent(new_job)
        stored[key] = Outcome(record, duplicate=not inserted)
        if inserted:
            summary.new += 1
            summary.qualified += int(new_job.qualified)
            summary.ai_analyzed += int(new_job.ai_analysis is not None)

    seen: set[str] = set()
    result: BatchResult[T] = BatchResult(summary=summary)
    for key in keys:
        outcome = stored[key]
        duplicate = outcome.duplicate or key in seen
        seen.add(key)
        result.outcomes.append(Outcome(outcome.job, duplicate=duplicate))
    summary.duplicates = sum(o.duplicate for o in result.outcomes)
    return result
