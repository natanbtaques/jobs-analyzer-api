"""Job analysis with free models, ported from analyzeOneJob/analyzeTopJobs in jobs-scraper-ai/lib/ai.ts."""

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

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
    model: str = ""

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class AIProvider:
    name: str
    url: str
    model: str
    api_key: str
    timeout_s: float
    max_attempts: int
    # Reasoning models spend tokens thinking before they answer; without the extra room the answer comes back cut
    reasoning_tokens: int = 0
    extra_body: Mapping[str, Any] = field(default_factory=dict)


def build_user_prompt(job: JobPosting) -> str:
    return f"""Title: {job.title}
Company: {job.company}
Location: {job.location}
Salary: {job.salary or NO_SALARY}

Description:
{job.description}"""


def parse_ai_response(raw: str, model: str = "") -> AIAnalysis:
    fields = {"COMPANY:": "", "ROLE:": "", "FIT:": "", "FLAGS:": ""}
    for line in raw.strip().split("\n"):
        for prefix in fields:
            if line.startswith(prefix):
                fields[prefix] = line[len(prefix) :].strip()
                break

    company, role, fit, flags = fields.values()
    if not company and not role and not fit:
        return AIAnalysis(company=raw[:500], role="", fit="", flags="", raw=raw, model=model)
    return AIAnalysis(company=company, role=role, fit=fit, flags=flags, raw=raw, model=model)


# Free tiers fail in bursts: OpenRouter's daily cap (429) and Gemini's "high demand" (503)
RETRYABLE_STATUSES = frozenset({429, 503})


def providers_from(settings: Settings) -> list[AIProvider]:
    """The providers with a key, in the order they are tried."""
    providers = []
    if settings.openrouter_api_key and settings.openrouter_api_key.get_secret_value():
        providers.append(
            AIProvider(
                name="OpenRouter",
                url=settings.openrouter_url,
                model=settings.openrouter_model,
                api_key=settings.openrouter_api_key.get_secret_value(),
                timeout_s=settings.openrouter_timeout_ms / 1000,
                max_attempts=1,
                reasoning_tokens=settings.openrouter_reasoning_tokens,
                extra_body={"reasoning": {"effort": "low"}},
            )
        )
    if settings.gemini_api_key and settings.gemini_api_key.get_secret_value():
        providers.append(
            AIProvider(
                name="Gemini",
                url=settings.gemini_url,
                model=settings.gemini_model,
                api_key=settings.gemini_api_key.get_secret_value(),
                timeout_s=settings.gemini_timeout_ms / 1000,
                max_attempts=settings.gemini_max_attempts,
            )
        )
    return providers


class AIAnalyzer:
    def __init__(self, settings: Settings, http_client: httpx.AsyncClient) -> None:
        self._settings = settings
        self._http = http_client
        self._providers = providers_from(settings)

    async def analyze_top(self, jobs: Sequence[JobPosting]) -> list[AIAnalysis | None]:
        if not self._providers:
            logger.info("No OPENROUTER_API_KEY or GEMINI_API_KEY — skipping AI analysis")
            return [None] * len(jobs)
        logger.info("Running AI analysis on %d jobs", len(jobs))
        slots = asyncio.Semaphore(self._settings.ai_concurrency)
        results = await asyncio.gather(*(self._analyze_one(job, slots) for job in jobs), return_exceptions=True)
        return [r if isinstance(r, AIAnalysis) else None for r in results]

    async def _analyze_one(self, job: JobPosting, slots: asyncio.Semaphore) -> AIAnalysis | None:
        async with slots:
            try:
                # One deadline for the whole fallback chain keeps the request under API Gateway's 30 s limit
                async with asyncio.timeout(self._settings.ai_timeout_ms / 1000):
                    for provider in self._providers:
                        content = await self._complete(provider, job)
                        if content is not None:
                            return parse_ai_response(content, model=provider.model)
            except TimeoutError:
                logger.error("AI analysis ran out of time for %r", job.title)
        return None

    async def _complete(self, provider: AIProvider, job: JobPosting) -> str | None:
        settings = self._settings
        for attempt in range(1, provider.max_attempts + 1):
            if attempt > 1:
                await asyncio.sleep(settings.ai_retry_delay_ms / 1000)
            try:
                # httpx's timeout applies per read; this caps the whole call, including a slowly trickling response
                async with asyncio.timeout(provider.timeout_s):
                    response = await self._http.post(
                        provider.url,
                        headers={"Authorization": f"Bearer {provider.api_key}"},
                        json={
                            "model": provider.model,
                            "max_tokens": settings.ai_max_tokens + provider.reasoning_tokens,
                            "temperature": settings.ai_temperature,
                            **provider.extra_body,
                            "messages": [
                                {"role": "system", "content": SYSTEM_PROMPT},
                                {"role": "user", "content": build_user_prompt(job)},
                            ],
                        },
                        timeout=provider.timeout_s,
                    )
            except (TimeoutError, httpx.TimeoutException):
                logger.error(
                    "%s timed out for %r (attempt %d/%d)", provider.name, job.title, attempt, provider.max_attempts
                )
                continue
            except httpx.HTTPError as exc:
                logger.error("%s error for %r: %s", provider.name, job.title, type(exc).__name__)
                continue

            if response.is_error:
                logger.error(
                    "%s returned HTTP %s for %r (attempt %d/%d)",
                    provider.name,
                    response.status_code,
                    job.title,
                    attempt,
                    provider.max_attempts,
                )
                if response.status_code in RETRYABLE_STATUSES:
                    continue
                return None

            try:
                content = response.json()["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError):
                content = None
            if isinstance(content, str) and content:
                return content
            logger.error("%s returned empty content for %r", provider.name, job.title)
            return None
        return None
