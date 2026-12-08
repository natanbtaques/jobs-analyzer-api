import hashlib
from urllib.parse import urlsplit, urlunsplit

from app.core.domain import JobPosting

# LinkedIn adds per-scrape tracking params (?refId=&trackingId=); the job id is in the path.
# Other hosts keep the query, which may identify the job (e.g. ?jk=).
_TRACKING_QUERY_HOSTS = ("linkedin.com",)


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    host = parts.netloc.lower()
    tracking_only = any(host == h or host.endswith(f".{h}") for h in _TRACKING_QUERY_HOSTS)
    return urlunsplit((parts.scheme.lower(), host, parts.path.rstrip("/"), "" if tracking_only else parts.query, ""))


def _normalize_text(value: str) -> str:
    return " ".join(value.lower().split())


def dedup_key(job: JobPosting) -> str:
    """By the source's job id, then by url, then by title + company."""
    if job.external_id:
        basis = f"id:{job.external_id}"
    elif job.url:
        basis = f"url:{normalize_url(job.url)}"
    else:
        basis = f"title_company:{_normalize_text(job.title)}|{_normalize_text(job.company)}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()
