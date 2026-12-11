from dataclasses import dataclass
from typing import Literal

Market = Literal["brazil", "international"]
Track = Literal["frontend", "backend"]
JobTrack = Literal["frontend", "backend", "fullstack"]
MatchLocation = Literal["title", "description"]
RejectionReason = Literal["no_keywords", "below_min_score"]
JobStatus = Literal["new", "applied", "ignored"]
JobSort = Literal["score", "recent"]


@dataclass(slots=True)
class JobPosting:
    title: str
    company: str
    location: str
    description: str
    salary: str | None = None
    url: str | None = None
    external_id: str | None = None
    posted_at: str | None = None
