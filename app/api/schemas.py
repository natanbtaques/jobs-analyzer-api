import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, UrlConstraints, field_validator

from app.core.analyzer import JobInput

MarketName = Literal["brazil", "international"]
JobStatus = Literal["new", "applied", "ignored"]

WebUrl = Annotated[HttpUrl, UrlConstraints(max_length=2048, allowed_schemes=["http", "https"])]


class JobIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=300)
    company: str = Field(min_length=1, max_length=200)
    location: str = Field(default="", max_length=200)
    # Longer descriptions are accepted and truncated server-side before scoring, like the scraper does
    description: str = Field(default="", max_length=20000)
    salary: str | None = Field(default=None, max_length=200)
    url: WebUrl | None = None

    @field_validator("url", "salary", mode="before")
    @classmethod
    def blank_to_none(cls, value: object) -> object:
        # The scraper sends "" for missing values
        return None if isinstance(value, str) and not value.strip() else value

    def to_input(self) -> JobInput:
        return JobInput(
            title=self.title,
            company=self.company,
            location=self.location,
            description=self.description,
            salary=self.salary,
            url=str(self.url) if self.url else None,
        )


class BatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jobs: list[JobIn] = Field(min_length=1, max_length=100)


class StatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: JobStatus


class KeywordOut(BaseModel):
    keyword: str
    location: Literal["title", "description"]
    weight: int
    track: Literal["frontend", "backend"]


class AdjustmentOut(BaseModel):
    rule: str
    points: int
    reason: str


class BreakdownOut(BaseModel):
    keywords: list[KeywordOut]
    adjustments: list[AdjustmentOut]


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
    market: MarketName
    score: int
    qualified: bool
    rejection_reason: Literal["no_keywords", "below_min_score"] | None
    track: Literal["frontend", "backend", "fullstack"]
    frontend_score: int
    backend_score: int
    breakdown: BreakdownOut
    ai_analysis: AIAnalysisOut | None
    status: JobStatus
    created_at: datetime
    updated_at: datetime


class AnalysisOut(JobOut):
    duplicate: bool


class BatchSummaryOut(BaseModel):
    received: int
    new: int
    duplicates: int
    qualified: int
    ai_analyzed: int


class BatchOut(BaseModel):
    results: list[AnalysisOut]
    summary: BatchSummaryOut


class JobListOut(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[JobOut]


def analysis_out(job: Any, duplicate: bool) -> AnalysisOut:
    return AnalysisOut.model_validate({**JobOut.model_validate(job).model_dump(), "duplicate": duplicate})
