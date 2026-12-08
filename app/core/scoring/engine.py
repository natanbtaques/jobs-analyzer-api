"""Scoring engine, ported from scoreJob/scoreJobs in jobs-scraper-ai/lib/scoring.ts."""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Literal

from app.core.scoring import rules
from app.core.scoring.keywords import ALL_KEYWORDS, TIER_MAIN, KeywordDef, Track
from app.core.scoring.rules import Adjustment, Market

# Below this, jobs matched only incidental keywords (e.g. "SharePoint" + JavaScript scored 14)
MIN_SCORE = 30

JobTrack = Literal["frontend", "backend", "fullstack"]
MatchLocation = Literal["title", "description"]
RejectionReason = Literal["no_keywords", "below_min_score"]


@dataclass(frozen=True, slots=True)
class JobText:
    title: str
    company: str
    location: str
    description: str


@dataclass(frozen=True, slots=True)
class KeywordMatch:
    keyword: str
    location: MatchLocation
    weight: int
    track: Track


@dataclass(frozen=True, slots=True)
class ScoreResult:
    score: int
    qualified: bool
    rejection_reason: RejectionReason | None
    frontend_score: int
    backend_score: int
    track: JobTrack
    keywords: list[KeywordMatch] = field(default_factory=list)
    adjustments: list[Adjustment] = field(default_factory=list)


def _js_round(value: float) -> int:
    # Math.round rounds .5 up; Python's round() rounds half to even
    return math.floor(value + 0.5)


def match_keywords(text: str, location: MatchLocation, keywords: Sequence[KeywordDef]) -> list[KeywordMatch]:
    weight_index = 0 if location == "title" else 1
    return [
        KeywordMatch(keyword=k.label, location=location, weight=k.weights[weight_index], track=k.track)
        for k in keywords
        if k.pattern.search(text)
    ]


def react_matches(title_lower: str, desc_lower: str) -> list[KeywordMatch]:
    full_text = f"{title_lower} {desc_lower}"
    if not rules.REACT_PATTERN.search(full_text):
        return []
    multiplier = rules.react_weight(full_text)
    if multiplier <= 0:
        return []
    matches: list[KeywordMatch] = []
    if rules.REACT_PATTERN.search(title_lower):
        matches.append(KeywordMatch("React", "title", _js_round(TIER_MAIN[0] * multiplier), "frontend"))
    if rules.REACT_PATTERN.search(desc_lower):
        matches.append(KeywordMatch("React", "description", _js_round(TIER_MAIN[1] * multiplier), "frontend"))
    return matches


def dedupe_matches(matches: Iterable[KeywordMatch]) -> list[KeywordMatch]:
    """Same keyword + same location: keep the highest weight (first one wins ties, like the TS Map)."""
    best: dict[tuple[str, str], KeywordMatch] = {}
    for match in matches:
        key = (match.keyword, match.location)
        existing = best.get(key)
        if existing is None or match.weight > existing.weight:
            best[key] = match
    return list(best.values())


def resolve_track(frontend_score: int, backend_score: int) -> JobTrack:
    if frontend_score > 0 and backend_score > 0:
        return "fullstack"
    if frontend_score > backend_score:
        return "frontend"
    return "backend"


def compute_adjustments(job: JobText, market: Market) -> list[Adjustment]:
    adjustments = [
        rules.work_modality(job.title, job.description, job.location),
        rules.seniority(job.title, job.description, market),
        rules.location_penalty(job.title, job.description, job.location),
        rules.gig_penalty(job.description, job.company),
        rules.work_auth_penalty(job.description),
    ]
    if market == "international":
        adjustments.append(rules.abroad_eligibility(job.description, job.location))
    adjustments.append(rules.stack_mismatch(job.title, job.description))
    adjustments.append(rules.requirements_penalty(job.title, job.description))
    return adjustments


def score_job(job: JobText, market: Market = "brazil") -> ScoreResult:
    title_lower = job.title.lower()
    desc_lower = job.description.lower()

    raw_matches = [
        *match_keywords(title_lower, "title", ALL_KEYWORDS),
        *match_keywords(desc_lower, "description", ALL_KEYWORDS),
        *react_matches(title_lower, desc_lower),
    ]
    keywords = dedupe_matches(raw_matches)
    frontend_score = sum(m.weight for m in keywords if m.track == "frontend")
    backend_score = sum(m.weight for m in keywords if m.track == "backend")

    adjustments = compute_adjustments(job, market)
    score = frontend_score + backend_score + sum(a.points for a in adjustments)

    # The TS scoreJob returns null in both cases; here the job is kept with the reason it was rejected
    rejection_reason: RejectionReason | None = None
    if not keywords:
        rejection_reason = "no_keywords"
    elif score < MIN_SCORE:
        rejection_reason = "below_min_score"

    return ScoreResult(
        score=score,
        qualified=rejection_reason is None,
        rejection_reason=rejection_reason,
        frontend_score=frontend_score,
        backend_score=backend_score,
        track=resolve_track(frontend_score, backend_score),
        keywords=keywords,
        adjustments=[a for a in adjustments if a.points != 0],
    )


def score_jobs(jobs: Sequence[JobText], market: Market = "brazil") -> list[tuple[JobText, ScoreResult]]:
    """Qualified jobs only, highest score first (stable, like Array.prototype.sort)."""
    scored = [(job, score_job(job, market)) for job in jobs]
    qualified = [pair for pair in scored if pair[1].qualified]
    return sorted(qualified, key=lambda pair: pair[1].score, reverse=True)
