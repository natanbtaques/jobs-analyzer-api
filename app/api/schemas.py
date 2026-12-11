import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, UrlConstraints

from app.core.analyzer import BatchSummary
from app.core.domain import JobPosting, JobStatus, JobTrack, Market, RejectionReason
from app.core.scoring.engine import KeywordMatch
from app.core.scoring.rules import Adjustment

WebUrl = Annotated[HttpUrl, UrlConstraints(max_length=2048, allowed_schemes=["http", "https"])]

JOB_EXAMPLE = {
    "title": "Desenvolvedor Front-end Pleno (React)",
    "company": "Acme",
    "location": "São Paulo, SP, Brazil",
    "description": "100% remoto. React, TypeScript, Next.js e Jest.",
    "salary": "R$ 8.000",
    "url": "https://www.linkedin.com/jobs/view/4497428048",
    "external_id": "4497428048",
    "posted_at": "2026-12-08",
}


class ErrorOut(BaseModel):
    detail: str


UNAUTHORIZED: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorOut, "description": "Missing or invalid `X-API-Key` header"}
}
NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"model": ErrorOut, "description": "No job with this id"}}


class JobIn(BaseModel):
    """A job posting to analyze."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, json_schema_extra={"examples": [JOB_EXAMPLE]})

    title: str = Field(min_length=1, max_length=300)
    company: str = Field(min_length=1, max_length=200)
    location: str = Field(default="", max_length=200, description="Decides the market: `brazil` or `international`")
    description: str = Field(
        default="", max_length=20000, description="Scored and stored truncated to 5,000 characters"
    )
    salary: str | None = Field(default=None, max_length=200)
    url: WebUrl | None = Field(default=None, description="http(s) only")
    external_id: str | None = Field(
        default=None,
        max_length=100,
        pattern=r"^[A-Za-z0-9_-]+$",
        description="Job id at the source (e.g. the LinkedIn job id). Used first for dedup",
    )
    posted_at: str | None = Field(default=None, max_length=50, description="Publication date at the source")

    def to_posting(self) -> JobPosting:
        return JobPosting(**self.model_dump(exclude={"url"}), url=str(self.url) if self.url else None)


class BatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jobs: list[JobIn] = Field(min_length=1, max_length=100)


class StatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{"status": "applied"}]})

    status: JobStatus


class BreakdownOut(BaseModel):
    keywords: list[KeywordMatch] = Field(description="Matched keywords and the points each one added")
    adjustments: list[Adjustment] = Field(description="Bonuses and penalties applied, with the rule and reason")


class AIAnalysisOut(BaseModel):
    company: str
    role: str
    fit: str
    flags: str
    model: str = Field(description="Model that wrote the analysis (OpenRouter or Gemini)")


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(description="Id in this API (not the source's id, see `external_id`)")
    title: str
    company: str
    location: str
    url: str | None
    external_id: str | None
    posted_at: str | None
    salary: str | None
    description: str
    market: Market
    score: int = Field(description="Keyword points plus bonuses and penalties")
    qualified: bool = Field(description="False when the job matched no keywords or scored below 30")
    rejection_reason: RejectionReason | None
    track: JobTrack
    frontend_score: int
    backend_score: int
    breakdown: BreakdownOut = Field(description="How the score was built")
    ai_analysis: AIAnalysisOut | None = Field(description="Only for the top jobs of a batch, when AI is enabled")
    status: JobStatus
    created_at: datetime
    updated_at: datetime


class AnalysisOut(JobOut):
    duplicate: bool = Field(description="True when the job was already stored; it is returned without re-analysis")

    @classmethod
    def build(cls, job: object, duplicate: bool) -> "AnalysisOut":
        return cls(**dict(JobOut.model_validate(job)), duplicate=duplicate)


class BatchOut(BaseModel):
    results: list[AnalysisOut] = Field(description="One result per job, in the order of the request")
    summary: BatchSummary


class JobListOut(BaseModel):
    total: int = Field(description="Jobs matching the filters, before pagination")
    limit: int
    offset: int
    items: list[JobOut]


class WeekCountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    week: date = Field(description="Monday that starts the week (UTC)")
    received: int = Field(description="Jobs stored that week, rejected included")
    qualified: int


class StatsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    total: int = Field(description="Every stored job, rejected included")
    qualified: int
    ai_analyzed: int = Field(description="Jobs with an AI analysis")
    by_status: dict[JobStatus, int] = Field(description="Qualified jobs per status")
    by_market: dict[Market, int] = Field(description="Qualified jobs per market")
    rejected_by_reason: dict[RejectionReason, int] = Field(description="Rejected jobs per reason")
    per_week: list[WeekCountOut] = Field(description="Weeks with at least one job, oldest first")


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    db: Literal["ok", "error"]
    ai_enabled: bool = Field(description="False when neither `OPENROUTER_API_KEY` nor `GEMINI_API_KEY` is set")
