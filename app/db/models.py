import uuid
from datetime import datetime
from typing import Any, get_args

from sqlalchemy import CheckConstraint, DateTime, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.domain import JobStatus, JobTrack, Market, RejectionReason
from app.db.base import Base


def _in(column: str, literal: object) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in get_args(literal))})"


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(_in("market", Market), name="market"),
        CheckConstraint(_in("track", JobTrack), name="track"),
        CheckConstraint(_in("status", JobStatus), name="status"),
        CheckConstraint(f"rejection_reason IS NULL OR {_in('rejection_reason', RejectionReason)}", name="rejection"),
        Index("ix_jobs_listing", "qualified", "market", "score"),
        Index("ix_jobs_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    dedup_key: Mapped[str] = mapped_column(String(64), unique=True)
    url: Mapped[str | None] = mapped_column(String(2048))
    external_id: Mapped[str | None] = mapped_column(String(100))
    posted_at: Mapped[str | None] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(300))
    company: Mapped[str] = mapped_column(String(200))
    location: Mapped[str] = mapped_column(String(200))
    salary: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    market: Mapped[str] = mapped_column(String(16))
    score: Mapped[int]
    qualified: Mapped[bool]
    rejection_reason: Mapped[str | None] = mapped_column(String(32))
    track: Mapped[str] = mapped_column(String(16))
    frontend_score: Mapped[int]
    backend_score: Mapped[int]
    breakdown: Mapped[dict[str, Any]] = mapped_column(JSONB)
    ai_analysis: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), default="new", server_default="new")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
