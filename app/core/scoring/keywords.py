"""Keyword tiers and lists, ported in order from jobs-scraper-ai/lib/scoring.ts."""

from dataclasses import dataclass
from typing import Literal

import regex

from app.core.jsregex import js_re

Track = Literal["frontend", "backend"]
Weights = tuple[int, int]  # (title weight, description weight)

TIER_MAIN: Weights = (20, 10)  # Natan's core stacks: React, Next.js, Node.js, Jest, TypeScript, JavaScript
TIER1: Weights = (10, 5)
TIER2: Weights = (6, 3)
TIER3: Weights = (3, 1)


@dataclass(frozen=True, slots=True)
class KeywordDef:
    pattern: regex.Pattern[str]
    label: str
    weights: Weights
    track: Track


_JS_SPECIAL = regex.compile(r"[.*+?^${}()|\[\]\\]")


def kw(label: str, weights: Weights, track: Track, pattern: str | None = None) -> KeywordDef:
    source = pattern if pattern is not None else rf"\b{_JS_SPECIAL.sub(lambda m: '\\' + m[0], label)}\b"
    return KeywordDef(pattern=js_re(source), label=label, weights=weights, track=track)


FRONTEND_KEYWORDS: tuple[KeywordDef, ...] = (
    # Tier 1 — role-defining (English)
    kw("frontend engineer", TIER1, "frontend", r"\bfront[\s-]?end\s+engineer"),
    kw("frontend developer", TIER1, "frontend", r"\bfront[\s-]?end\s+developer"),
    kw("React developer", TIER1, "frontend", r"\breact\s+developer"),
    kw("UI engineer", TIER1, "frontend", r"\bui\s+engineer"),
    kw("mobile developer", TIER1, "frontend", r"\bmobile\s+developer"),
    kw("mobile engineer", TIER1, "frontend", r"\bmobile\s+engineer"),
    kw("React Native", TIER1, "frontend", r"\breact\s*native"),
    kw("Flutter", TIER1, "frontend"),
    kw("iOS developer", TIER1, "frontend", r"\bios\s+developer"),
    kw("Android developer", TIER1, "frontend", r"\bandroid\s+developer"),
    kw("full stack", TIER1, "frontend", r"\bfull[\s-]?stack"),
    # Tier 1 — role-defining (Portuguese / Brazil)
    kw("desenvolvedor frontend", TIER1, "frontend", r"\bdesenvolvedor\s+front[\s-]?end"),
    kw("desenvolvedor mobile", TIER1, "frontend", r"\bdesenvolvedor\s+mobile"),
    kw("desenvolvedor fullstack", TIER1, "frontend", r"\bdesenvolvedor\s+full[\s-]?stack"),
    kw("desenvolvedor iOS", TIER1, "frontend", r"\bdesenvolvedor\s+ios"),
    kw("desenvolvedor Android", TIER1, "frontend", r"\bdesenvolvedor\s+android"),
    # Tier 2 — strong indicators, specific tools/frameworks
    kw("Next.js", TIER_MAIN, "frontend", r"\bnext\.?js\b"),
    kw("Angular", TIER1, "frontend"),
    kw("RxJS", TIER2, "frontend", r"\brxjs\b"),
    kw("NgRx", TIER2, "frontend", r"\bngrx\b"),
    kw("Angular Material", TIER2, "frontend", r"\bangular\s+material\b"),
    kw("Vue", TIER1, "frontend", r"\bvue(\.?js)?\b"),
    kw("Svelte", TIER2, "frontend"),
    kw("TypeScript", TIER_MAIN, "frontend"),
    kw("Tailwind", TIER2, "frontend", r"\btailwind"),
    kw("Styled Components", TIER2, "frontend", r"\bstyled[\s-]?components"),
    kw("Redux", TIER2, "frontend"),
    kw("Zustand", TIER2, "frontend"),
    kw("React Query", TIER2, "frontend", r"\breact[\s-]?query"),
    kw("Vite", TIER2, "frontend"),
    kw("Webpack", TIER2, "frontend"),
    kw("Storybook", TIER2, "frontend"),
    kw("Figma", TIER2, "frontend"),
    kw("Responsive Design", TIER2, "frontend", r"\bresponsive\s+design"),
    kw("Accessibility", TIER2, "frontend", r"\baccessibility|a11y\b"),
    kw("SSR", TIER2, "frontend", r"\bssr\b"),
    kw("SSG", TIER2, "frontend", r"\bssg\b"),
    kw("SPA", TIER2, "frontend", r"\bspa\b"),
    kw("Expo", TIER2, "frontend"),
    kw("SwiftUI", TIER2, "frontend"),
    kw("Jetpack Compose", TIER2, "frontend", r"\bjetpack\s+compose"),
    kw("Swift", TIER2, "frontend"),
    kw("Kotlin", TIER2, "frontend"),
    kw("App Store", TIER2, "frontend", r"\bapp\s+store"),
    kw("Google Play", TIER2, "frontend", r"\bgoogle\s+play"),
    kw("Web Components", TIER2, "frontend", r"\bweb\s+components"),
    # Tier 3 — supporting signals
    kw("HTML", TIER3, "frontend"),
    kw("CSS", TIER3, "frontend", r"\bcss\b"),
    kw("JavaScript", TIER_MAIN, "frontend"),
    kw("SASS", TIER3, "frontend", r"\bsass\b"),
    kw("SCSS", TIER3, "frontend", r"\bscss\b"),
    kw("LESS", TIER3, "frontend", r"\bless\b"),
    kw("Bootstrap", TIER3, "frontend"),
    kw("Material UI", TIER3, "frontend", r"\bmaterial[\s-]?ui\b"),
    kw("Chakra UI", TIER3, "frontend", r"\bchakra[\s-]?ui\b"),
    kw("shadcn", TIER3, "frontend", r"\bshadcn"),
    kw("Design System", TIER3, "frontend", r"\bdesign\s+system"),
    kw("UI/UX", TIER3, "frontend", r"\bui\s*\/?\s*ux"),
    kw("PWA", TIER3, "frontend", r"\bpwa\b"),
    kw("mobile app", TIER3, "frontend", r"\bmobile\s+app"),
)

BACKEND_KEYWORDS: tuple[KeywordDef, ...] = (
    # Tier 1 — role-defining (English)
    kw("backend engineer", TIER1, "backend", r"\bback[\s-]?end\s+engineer"),
    kw("backend developer", TIER1, "backend", r"\bback[\s-]?end\s+developer"),
    kw("Node.js", TIER_MAIN, "backend", r"\bnode\.?js\b"),
    kw("API developer", TIER1, "backend", r"\bapi\s+developer"),
    kw("software engineer", TIER1, "backend", r"\bsoftware\s+engineer"),
    # Tier 1 — role-defining (Portuguese / Brazil)
    kw("desenvolvedor backend", TIER1, "backend", r"\bdesenvolvedor\s+back[\s-]?end"),
    kw("desenvolvedor de software", TIER1, "backend", r"\bdesenvolvedor\s+de\s+software"),
    kw("engenheiro de software", TIER1, "backend", r"\bengenheiro\s+de\s+software"),
    # Tier 2 — strong indicators
    kw("Express", TIER2, "backend", r"\bexpress\.?js?\b"),
    kw("NestJS", TIER2, "backend", r"\bnest\.?js\b"),
    kw("Fastify", TIER2, "backend"),
    kw("REST API", TIER2, "backend", r"\brest\s*api"),
    kw("GraphQL", TIER2, "backend"),
    kw("TypeORM", TIER2, "backend"),
    kw("Drizzle", TIER2, "backend"),
    kw("PostgreSQL", TIER2, "backend"),
    kw("MongoDB", TIER2, "backend"),
    kw("MySQL", TIER2, "backend"),
    kw("Redis", TIER2, "backend"),
    kw("Docker", TIER2, "backend"),
    kw("AWS", TIER2, "backend", r"\baws\b"),
    kw("GCP", TIER2, "backend", r"\bgcp\b"),
    kw("Azure", TIER2, "backend"),
    kw("Microservices", TIER2, "backend"),
    kw("Serverless", TIER2, "backend"),
    kw("Firebase", TIER2, "backend"),
    kw("Supabase", TIER2, "backend"),
    kw("Kafka", TIER2, "backend"),
    kw("RabbitMQ", TIER2, "backend"),
    kw("Kubernetes", TIER2, "backend"),
    kw("tRPC", TIER2, "backend", r"\btrpc\b"),
    kw("WebSocket", TIER2, "backend", r"\bwebsocket"),
    kw("OAuth", TIER2, "backend", r"\boauth"),
    kw("JWT", TIER2, "backend", r"\bjwt\b"),
    kw("Jest", TIER_MAIN, "backend", r"\bjest\b"),
    kw(
        "LLM",
        TIER2,
        "backend",
        r"\b(llms?|rag|openai|chatgpt|ia\s+generativa|generative\s+ai|gen\s?ai|ai\s+agents?|agentes?\s+de\s+ia)\b",
    ),
    kw("Cypress", TIER2, "backend"),
    kw("Testing Library", TIER2, "backend", r"\btesting[\s-]library\b"),
    # Tier 3 — supporting signals
    kw("SQL", TIER3, "backend", r"\bsql\b"),
    kw("NoSQL", TIER3, "backend", r"\bnosql\b"),
    kw("CI/CD", TIER3, "backend", r"\bci\s*\/?\s*cd\b"),
    kw("Git", TIER3, "backend", r"\bgit\b"),
    kw("Clean Code", TIER3, "backend", r"\bclean[\s-]?code"),
    kw("Linux", TIER3, "backend"),
    kw("Python", TIER2, "backend"),
    kw("Django", TIER2, "backend"),
    kw("FastAPI", TIER2, "backend"),
    kw("Nginx", TIER3, "backend", r"\bnginx\b"),
    kw("ElasticSearch", TIER3, "backend", r"\belastic\s*search"),
)

ALL_KEYWORDS: tuple[KeywordDef, ...] = FRONTEND_KEYWORDS + BACKEND_KEYWORDS
