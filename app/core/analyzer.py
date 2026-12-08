"""Analysis pipeline, mirroring processDataset in jobs-scraper-ai/api/collect.ts.

Stored jobs are skipped, new jobs are scored per market, and the top `ai_top_n` get AI analysis.
"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from typing import Any, Protocol

from app.config import Settings
from app.core.ai import AIAnalyzer
from app.core.dedup import dedup_key
from app.core.domain import JobPosting, Market
from app.core.scoring.engine import ScoreResult, score_job
from app.core.scoring.market import detect_market


@dataclass(slots=True, kw_only=True)
class NewJob(JobPosting):
    dedup_key: str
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
    received: int
    new: int = 0
    duplicates: int = 0
    qualified: int = 0
    ai_analyzed: int = 0


@dataclass(slots=True)
class BatchResult[T]:
    outcomes: list[Outcome[T]]
    summary: BatchSummary


class JobRepository[T](Protocol):
    async def find_by_dedup_keys(self, keys: Sequence[str]) -> dict[str, T]: ...

    async def insert_if_absent(self, job: NewJob) -> tuple[T, bool]: ...


def build_breakdown(result: ScoreResult) -> dict[str, Any]:
    return {
        "keywords": [asdict(m) for m in result.keywords],
        "adjustments": [asdict(a) for a in result.adjustments],
    }


def score_new_job(job: JobPosting, key: str, settings: Settings) -> NewJob:
    posting = replace(job, description=job.description[: settings.description_max_chars])
    market = detect_market(job.location)
    result = score_job(posting, market)
    return NewJob(
        **asdict(posting),
        dedup_key=key,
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
    jobs: Sequence[JobPosting],
    repository: JobRepository[T],
    ai: AIAnalyzer,
    settings: Settings,
) -> BatchResult[T]:
    keys = [dedup_key(j.url, j.title, j.company) for j in jobs]
    existing = await repository.find_by_dedup_keys(list(set(keys)))

    new_jobs: dict[str, NewJob] = {}
    for job, key in zip(jobs, keys, strict=True):
        if key not in existing and key not in new_jobs:
            new_jobs[key] = score_new_job(job, key, settings)

    for_ai = select_for_ai(list(new_jobs.values()), settings)
    for job, analysis in zip(for_ai, await ai.analyze_top(for_ai), strict=True):
        if analysis is not None:
            job.ai_analysis = analysis.to_dict(ai.model)

    summary = BatchSummary(received=len(jobs))
    stored: dict[str, tuple[T, bool]] = {key: (job, False) for key, job in existing.items()}
    for key, new_job in new_jobs.items():
        record, inserted = await repository.insert_if_absent(new_job)
        stored[key] = (record, inserted)
        if inserted:
            summary.new += 1
            summary.qualified += new_job.qualified
            summary.ai_analyzed += new_job.ai_analysis is not None

    # Only the first occurrence of a key in the batch can be new; repeats are duplicates of it
    outcomes: list[Outcome[T]] = []
    seen: set[str] = set()
    for key in keys:
        record, inserted = stored[key]
        outcomes.append(Outcome(record, duplicate=not inserted or key in seen))
        seen.add(key)
    summary.duplicates = sum(o.duplicate for o in outcomes)
    return BatchResult(outcomes, summary)
