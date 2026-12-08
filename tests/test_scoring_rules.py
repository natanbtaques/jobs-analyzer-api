import pytest

from app.core.domain import Market
from app.core.scoring import rules
from app.core.scoring.engine import (
    KeywordMatch,
    _js_round,
    dedupe_matches,
    match_keywords,
    react_matches,
    resolve_track,
)
from app.core.scoring.keywords import ALL_KEYWORDS, BACKEND_KEYWORDS, FRONTEND_KEYWORDS
from app.core.scoring.market import detect_market


def test_keyword_list_sizes_match_typescript() -> None:
    assert len(FRONTEND_KEYWORDS) == 60
    assert len(BACKEND_KEYWORDS) == 49
    assert len({k.label for k in ALL_KEYWORDS}) == len(ALL_KEYWORDS)


def test_title_and_description_weights() -> None:
    title = {m.keyword: m.weight for m in match_keywords("react native typescript", "title", ALL_KEYWORDS)}
    desc = {m.keyword: m.weight for m in match_keywords("react native typescript", "description", ALL_KEYWORDS)}
    assert title == {"React Native": 10, "TypeScript": 20}
    assert desc == {"React Native": 5, "TypeScript": 10}


def test_default_pattern_needs_word_boundary() -> None:
    labels = {m.keyword for m in match_keywords("expressive gitlab htmlx", "description", ALL_KEYWORDS)}
    assert labels == set()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("react developer", [("title", 20), ("description", 10)]),
        ("react", [("title", 10), ("description", 5)]),
        ("chemical react", []),
    ],
)
def test_react_disambiguation(text: str, expected: list[tuple[str, int]]) -> None:
    assert [(m.location, m.weight) for m in react_matches(text, text)] == expected


def test_dedupe_keeps_highest_weight_per_location() -> None:
    matches = [
        KeywordMatch("X", "title", 3, "frontend"),
        KeywordMatch("X", "title", 6, "frontend"),
        KeywordMatch("X", "description", 1, "frontend"),
    ]
    assert [(m.location, m.weight) for m in dedupe_matches(matches)] == [("title", 6), ("description", 1)]


def test_js_round_rounds_half_up() -> None:
    assert _js_round(2.5) == 3
    assert _js_round(10.0) == 10


@pytest.mark.parametrize(
    ("frontend", "backend", "track"),
    [(10, 5, "fullstack"), (10, 0, "frontend"), (0, 10, "backend"), (0, 0, "backend")],
)
def test_resolve_track(frontend: int, backend: int, track: str) -> None:
    assert resolve_track(frontend, backend) == track


@pytest.mark.parametrize(
    ("title", "description", "location", "points"),
    [
        ("Dev", "Remoto", "Cuiabá, MT", 60),
        ("Dev Híbrido", "100% remoto", "São Paulo", -300),
        ("Dev", "Modelo híbrido, 2 dias presenciais", "São Paulo", -300),
        ("Dev", "Experiência com aplicativos híbridos. Remoto.", "Brasil", 60),
        ("Dev", "Home office, escritório ou modelo híbrido", "Brasil", 60),
        ("Dev", "Trabalho presencial", "Brasil", -15),
        ("Dev", "", "Brasil", 0),
    ],
)
def test_work_modality(title: str, description: str, location: str, points: int) -> None:
    assert rules.work_modality(title, description, location).points == points


@pytest.mark.parametrize(
    ("title", "description", "market", "points"),
    [
        ("Desenvolvedor Front-end PL", "", "brazil", 60),
        ("Mid-level Engineer", "", "brazil", 60),
        ("Dev PL/SQL", "", "brazil", 0),
        ("Dev Sênior", "", "brazil", 0),
        ("Dev Júnior", "", "brazil", 5),
        ("Junior Engineer", "", "international", 60),
        ("Dev Pleno", "", "international", 5),
        ("Senior Engineer", "", "international", -30),
    ],
)
def test_seniority(title: str, description: str, market: Market, points: int) -> None:
    assert rules.seniority(title, description, market).points == points


@pytest.mark.parametrize(
    ("description", "company", "points"),
    [
        ("", "Turing", -80),
        ("Spanish proficiency is a must", "Acme", -120),
        ("Paid via PayPal or Airtm", "Acme", -120),
        ("US-based client. Contract assignments require fixed weekly hours", "Acme", -60),
        ("", "Acme", 0),
    ],
)
def test_gig_penalty(description: str, company: str, points: int) -> None:
    assert rules.gig_penalty(description, company).points == points


@pytest.mark.parametrize(
    ("description", "points"),
    [
        ("You must be authorized to work in the US", -200),
        ("US citizenship required", -200),
        ("Candidates must be based in the UK", -150),
        ("We do not sponsor visas", -100),
        ("Open to everyone", 0),
    ],
)
def test_work_auth_penalty(description: str, points: int) -> None:
    assert rules.work_auth_penalty(description).points == points


@pytest.mark.parametrize(
    ("description", "location", "points"),
    [
        ("Hiring across LATAM", "Remote", 50),
        ("LATAM welcome. 401(k) match", "Remote", 0),
        ("Great 401k plan", "Remote", -150),
        ("Remote role", "Austin, TX", -100),
        ("Remote role", "Remote", 0),
    ],
)
def test_abroad_eligibility(description: str, location: str, points: int) -> None:
    assert rules.abroad_eligibility(description, location).points == points


@pytest.mark.parametrize(
    ("title", "description", "location", "points"),
    [
        ("Dev", "", "London, United Kingdom", -30),
        ("Dev", "remote", "London, United Kingdom", 0),
        ("Dev", "", "Curitiba, PR", 0),
        # JS \b makes "bogotá" unmatchable before a comma; "colombia" still matches
        ("Dev", "", "Bogotá, Colombia", -30),
        ("Dev", "", "Bogotá", 0),
    ],
)
def test_location_penalty(title: str, description: str, location: str, points: int) -> None:
    assert rules.location_penalty(title, description, location).points == points


@pytest.mark.parametrize(
    ("title", "description", "points"),
    [
        ("Desenvolvedor Java", "", -300),
        ("Desenvolvedor .NET", "", -300),
        ("ASP.NET Developer", "", -300),
        ("SharePoint Developer", "", -300),
        ("Estagiário Front-end", "", -300),
        ("QA Engineer", "", -300),
        ("Frontend Developer", "Backend em Java", 0),
        ("Desenvolvedor Full Stack", "Backend em Java e Spring Boot", -300),
        ("Desenvolvedor Full Stack", "Java ou Node.js", 0),
        ("Backend Developer", "Node.js", -50),
        ("Software Engineer", "TypeScript", 0),
    ],
)
def test_stack_mismatch(title: str, description: str, points: int) -> None:
    assert rules.stack_mismatch(title, description).points == points


@pytest.mark.parametrize(
    ("title", "description", "points"),
    [
        ("Vaga PcD - Frontend", "", -300),
        ("Frontend", "Vaga exclusiva para PcD", -300),
        ("Frontend", "Vagas abertas a pessoas com deficiência e a todos", 0),
        ("Frontend", "6+ anos de experiência com React", -300),
        ("Frontend", "At least 7 years of experience", -300),
        ("Frontend", "3-7 years of experience", 0),
        ("Frontend", "Experiência de 8 anos", -300),
        ("Frontend", "Seu filho de 6 anos", 0),
        ("Frontend", "Necessário residir em Lisboa", -300),
        ("Frontend", "Necessário residir no Brasil", 0),
    ],
)
def test_requirements_penalty(title: str, description: str, points: int) -> None:
    assert rules.requirements_penalty(title, description).points == points


@pytest.mark.parametrize(
    ("location", "market"),
    [
        ("São Paulo, SP", "brazil"),
        ("Brazil", "brazil"),
        ("Remote", "international"),
        ("Cuiabá, MT", "international"),
        ("Austin, TX", "international"),
    ],
)
def test_detect_market(location: str, market: str) -> None:
    assert detect_market(location) == market
