"""OpenRouter job analysis, ported from analyzeOneJob/analyzeTopJobs in jobs-scraper-ai/lib/ai.ts."""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass

import httpx

from app.config import Settings
from app.core.domain import JobPosting

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """Analyze this job for a developer with two profiles:

PROFILE A - Frontend & Mobile:
Experienced with React, Next.js, Vue.js, TypeScript. Mobile development with React Native
and Flutter. UI/UX sensibility, responsive design, accessibility. State management
(Redux, Zustand). Testing (Jest, Cypress, Playwright). Design systems and component libraries.

PROFILE B - Backend & Full Stack:
Node.js, Express, NestJS. REST APIs and GraphQL. Databases (PostgreSQL, MongoDB, Redis).
Cloud infrastructure (AWS, GCP, Vercel). Docker, CI/CD pipelines. Authentication (OAuth, JWT).
Real-time systems (WebSocket). Serverless architecture.

Respond in EXACTLY this format:
COMPANY: [1-2 sentences about company]
ROLE: [1-2 sentences about day-to-day work]
FIT: [1-2 sentences on why it matches]
FLAGS: [1 sentence: red flags or standout positives]"""

NO_SALARY = "Not listed"


@dataclass(frozen=True, slots=True)
class AIAnalysis:
    company: str
    role: str
    fit: str
    flags: str
    raw: str

    def to_dict(self, model: str) -> dict[str, str]:
        return {**asdict(self), "model": model}


def build_user_prompt(job: JobPosting) -> str:
    return f"""Title: {job.title}
Company: {job.company}
Location: {job.location}
Salary: {job.salary or NO_SALARY}

Description:
{job.description}"""


def parse_ai_response(raw: str) -> AIAnalysis:
    fields = {"COMPANY:": "", "ROLE:": "", "FIT:": "", "FLAGS:": ""}
    for line in raw.strip().split("\n"):
        for prefix in fields:
            if line.startswith(prefix):
                fields[prefix] = line[len(prefix) :].strip()
                break

    company, role, fit, flags = fields.values()
    if not company and not role and not fit:
        return AIAnalysis(company=raw[:500], role="", fit="", flags="", raw=raw)
    return AIAnalysis(company=company, role=role, fit=fit, flags=flags, raw=raw)


class AIAnalyzer:
    def __init__(self, settings: Settings, http_client: httpx.AsyncClient) -> None:
        self._settings = settings
        self._http = http_client

    @property
    def model(self) -> str:
        return self._settings.ai_model

    async def _analyze_one(self, job: JobPosting, api_key: str, slots: asyncio.Semaphore) -> AIAnalysis | None:
        async with slots:
            try:
                # httpx's timeout applies per read; this caps the whole call, including a slowly trickling response
                async with asyncio.timeout(self._settings.ai_timeout_ms / 1000):
                    response = await self._request(job, api_key)
            except (TimeoutError, httpx.TimeoutException):
                logger.error("AI analysis timed out for %r", job.title)
                return None
            except httpx.HTTPError as exc:
                logger.error("AI analysis error for %r: %s", job.title, type(exc).__name__)
                return None

        if response.is_error:
            logger.error("AI analysis failed for %r: HTTP %s", job.title, response.status_code)
            return None

        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            content = None
        if not isinstance(content, str) or not content:
            logger.error("AI returned empty content for %r", job.title)
            return None
        return parse_ai_response(content)

    async def _request(self, job: JobPosting, api_key: str) -> httpx.Response:
        settings = self._settings
        return await self._http.post(
            settings.openrouter_url,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": settings.ai_model,
                "max_tokens": settings.ai_max_tokens,
                "temperature": settings.ai_temperature,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": build_user_prompt(job)},
                ],
            },
            timeout=settings.ai_timeout_ms / 1000,
        )

    async def analyze_top(self, jobs: Sequence[JobPosting]) -> list[AIAnalysis | None]:
        key = self._settings.openrouter_api_key
        if key is None or not key.get_secret_value():
            logger.info("No OPENROUTER_API_KEY — skipping AI analysis")
            return [None] * len(jobs)
        logger.info("Running AI analysis on %d jobs", len(jobs))
        slots = asyncio.Semaphore(self._settings.ai_concurrency)
        results = await asyncio.gather(
            *(self._analyze_one(job, key.get_secret_value(), slots) for job in jobs), return_exceptions=True
        )
        return [r if isinstance(r, AIAnalysis) else None for r in results]
