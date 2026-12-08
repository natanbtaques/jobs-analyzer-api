import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, UrlConstraints, field_validator

from app.core.analyzer import BatchSummary
from app.core.domain import JobPosting, JobStatus, JobTrack, Market, RejectionReason
from app.core.scoring.engine import KeywordMatch
from app.core.scoring.rules import Adjustment

WebUrl = Annotated[HttpUrl, UrlConstraints(max_length=2048, allowed_schemes=["http", "https"])]


class JobIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=300)
    company: str = Field(min_length=1, max_length=200)
    location: str = Field(default="", max_length=200)
    # Longer descriptions are accepted and truncated before scoring, like the scraper does
    description: str = Field(default="", max_length=20000)
    salary: str | None = Field(default=None, max_length=200)
    url: WebUrl | None = None

    @field_validator("url", "salary", mode="before")
    @classmethod
    def blank_to_none(cls, value: object) -> object:
        # The scraper sends "" for missing values
        return None if isinstance(value, str) and not value.strip() else value

    def to_posting(self) -> JobPosting:
        return JobPosting(**self.model_dump(exclude={"url"}), url=str(self.url) if self.url else None)


class BatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jobs: list[JobIn] = Field(min_length=1, max_length=100)


class StatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: JobStatus


class BreakdownOut(BaseModel):
    keywords: list[KeywordMatch]
    adjustments: list[Adjustment]


class AIAnalysisOut(BaseModel):
    company: str
    role: str
    fit: str
    flags: str
    model: str


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    company: str
    location: str
    url: str | None
    salary: str | None
    description: str
    market: Market
    score: int
    qualified: bool
    rejection_reason: RejectionReason | None
    track: JobTrack
    frontend_score: int
    backend_score: int
    breakdown: BreakdownOut
    ai_analysis: AIAnalysisOut | None
    status: JobStatus
    created_at: datetime
    updated_at: datetime


class AnalysisOut(JobOut):
    duplicate: bool

    @classmethod
    def build(cls, job: object, duplicate: bool) -> "AnalysisOut":
        return cls(**dict(JobOut.model_validate(job)), duplicate=duplicate)


class BatchOut(BaseModel):
    results: list[AnalysisOut]
    summary: BatchSummary


class JobListOut(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[JobOut]
