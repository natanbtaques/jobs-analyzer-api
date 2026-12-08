"""Compares the Python port with the real TypeScript scoreJob output (see scripts/export_ts_scores.ts)."""

import json
from pathlib import Path
from typing import Any

import pytest

from app.core.domain import JobPosting, Market
from app.core.scoring.engine import score_job

FIXTURES = Path(__file__).parent / "fixtures"
JOBS: list[dict[str, str]] = json.loads((FIXTURES / "jobs.json").read_text(encoding="utf-8"))
EXPECTED: dict[str, dict[str, Any]] = json.loads((FIXTURES / "ts_expected.json").read_text(encoding="utf-8"))
MARKETS: tuple[Market, ...] = ("brazil", "international")


def to_posting(job: dict[str, str]) -> JobPosting:
    return JobPosting(**{k: v for k, v in job.items() if k != "id"})


def test_every_fixture_has_expectations() -> None:
    assert {job["id"] for job in JOBS} == set(EXPECTED)


@pytest.mark.parametrize("market", MARKETS)
@pytest.mark.parametrize("job", JOBS, ids=[job["id"] for job in JOBS])
def test_matches_typescript(job: dict[str, str], market: Market) -> None:
    expected = EXPECTED[job["id"]][market]
    result = score_job(to_posting(job), market)

    if expected is None:
        assert not result.qualified, f"TS dropped this job, Python scored {result.score}"
        return

    assert result.qualified
    assert result.score == expected["score"]
    assert result.track == expected["track"]
    assert result.frontend_score == expected["frontendScore"]
    assert result.backend_score == expected["backendScore"]
    assert [
        {"keyword": m.keyword, "location": m.location, "weight": m.weight, "track": m.track} for m in result.keywords
    ] == expected["matchedKeywords"]
