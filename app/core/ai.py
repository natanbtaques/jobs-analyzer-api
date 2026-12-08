"""OpenRouter job analysis, ported from analyzeOneJob/analyzeTopJobs in jobs-scraper-ai/lib/ai.ts."""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass

import httpx

from app.config import Settings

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
class AIJob:
    title: str
    company: str
    location: str
    salary: str | None
    description: str


@dataclass(frozen=True, slots=True)
class AIAnalysis:
    company: str
    role: str
    fit: str
    flags: str
    raw: str

    def to_dict(self, model: str) -> dict[str, str]:
        return {**asdict(self), "model": model}


def build_user_prompt(job: AIJob) -> str:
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
    # If parsing failed, keep the start of the raw answer in company
    if not company and not role and not fit:
        return AIAnalysis(company=raw[:500], role="", fit="", flags="", raw=raw)
    return AIAnalysis(company=company, role=role, fit=fit, flags=flags, raw=raw)


class AIAnalyzer:
    def __init__(self, settings: Settings, http_client: httpx.AsyncClient) -> None:
        self._settings = settings
        self._http = http_client

    @property
    def enabled(self) -> bool:
        return self._settings.ai_enabled

    @property
    def model(self) -> str:
        return self._settings.ai_model

    async def analyze_one(self, job: AIJob) -> AIAnalysis | None:
        settings = self._settings
        if settings.openrouter_api_key is None:
            return None
        try:
            response = await self._http.post(
                settings.openrouter_url,
                headers={"Authorization": f"Bearer {settings.openrouter_api_key.get_secret_value()}"},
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
        except httpx.TimeoutException:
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

    async def analyze_top(self, jobs: Sequence[AIJob]) -> list[AIAnalysis | None]:
        if not self.enabled:
            logger.info("No OPENROUTER_API_KEY — skipping AI analysis")
            return [None] * len(jobs)
        logger.info("Running AI analysis on %d jobs", len(jobs))
        results = await asyncio.gather(*(self.analyze_one(job) for job in jobs), return_exceptions=True)
        return [r if isinstance(r, AIAnalysis) else None for r in results]
