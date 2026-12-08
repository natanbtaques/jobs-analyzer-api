"""Compares the Python port with the real TypeScript scoreJob output (see scripts/export_ts_scores.ts)."""

import json
from pathlib import Path
from typing import Any

import pytest

from app.core.scoring.engine import JobText, score_job
from app.core.scoring.rules import Market

FIXTURES = Path(__file__).parent / "fixtures"
JOBS: list[dict[str, str]] = json.loads((FIXTURES / "jobs.json").read_text(encoding="utf-8"))
EXPECTED: dict[str, dict[str, Any]] = json.loads((FIXTURES / "ts_expected.json").read_text(encoding="utf-8"))
MARKETS: tuple[Market, ...] = ("brazil", "international")


def to_job_text(job: dict[str, str]) -> JobText:
    return JobText(title=job["title"], company=job["company"], location=job["location"], description=job["description"])


def test_every_fixture_has_expectations() -> None:
    assert {job["id"] for job in JOBS} == set(EXPECTED)


@pytest.mark.parametrize("market", MARKETS)
@pytest.mark.parametrize("job", JOBS, ids=[job["id"] for job in JOBS])
def test_matches_typescript(job: dict[str, str], market: Market) -> None:
    expected = EXPECTED[job["id"]][market]
    result = score_job(to_job_text(job), market)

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
