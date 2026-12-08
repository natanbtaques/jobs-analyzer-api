import re
import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, HttpUrl, UrlConstraints, field_validator

from app.core.ai import NO_SALARY
from app.core.analyzer import BatchSummary
from app.core.domain import JobPosting, JobStatus, JobTrack, Market, RejectionReason
from app.core.scoring.engine import KeywordMatch
from app.core.scoring.rules import Adjustment

_STABLE_ID = re.compile(r"[A-Za-z0-9_-]{1,100}")
WebUrl = Annotated[HttpUrl, UrlConstraints(max_length=2048, allowed_schemes=["http", "https"])]


class JobIn(BaseModel):
    # The scraper posts its StoredJob as is, so its other fields (applicants, scrapedAt...) are ignored
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=300)
    company: str = Field(min_length=1, max_length=200)
    location: str = Field(default="", max_length=200)
    # Longer descriptions are accepted and truncated before scoring, like the scraper does
    description: str = Field(default="", max_length=20000)
    salary: str | None = Field(default=None, max_length=200)
    url: WebUrl | None = None
    external_id: str | None = Field(default=None, validation_alias=AliasChoices("external_id", "id"))
    posted_at: str | None = Field(default=None, max_length=50, validation_alias=AliasChoices("posted_at", "postedAt"))

    @field_validator("url", "salary", "posted_at", mode="before")
    @classmethod
    def blank_to_none(cls, value: object) -> object:
        # The scraper sends "" (and "Not listed" for salary) for missing values
        return None if isinstance(value, str) and value.strip() in ("", NO_SALARY) else value

    @field_validator("external_id", mode="before")
    @classmethod
    def stable_id_only(cls, value: object) -> str | None:
        # Without a LinkedIn id the scraper sends `${Date.now()}-${Math.random()}`, which would defeat dedup
        text = str(value).strip() if value is not None else ""
        return text if _STABLE_ID.fullmatch(text) else None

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
    external_id: str | None
    posted_at: str | None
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
