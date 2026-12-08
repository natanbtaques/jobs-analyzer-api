import hashlib
from urllib.parse import urlsplit, urlunsplit


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, parts.query, ""))


def _normalize_text(value: str) -> str:
    return " ".join(value.lower().split())


def dedup_key(url: str | None, title: str, company: str) -> str:
    """By url when there is one, otherwise by title + company."""
    if url and url.strip():
        basis = f"url:{normalize_url(url)}"
    else:
        basis = f"title_company:{_normalize_text(title)}|{_normalize_text(company)}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()
