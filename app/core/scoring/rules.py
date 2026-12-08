"""Bonus and penalty rules, ported from jobs-scraper-ai/lib/scoring.ts.

Each rule is a pure function that returns an Adjustment naming the branch that fired, so the API can
show how a score was built. Point values are identical to the TypeScript version.
"""

from dataclasses import dataclass
from typing import Literal

from app.core.jsregex import js_re

Market = Literal["brazil", "international"]


@dataclass(frozen=True, slots=True)
class Adjustment:
    rule: str
    points: int
    reason: str


def _none(rule: str) -> Adjustment:
    return Adjustment(rule, 0, "")


# --- Gig / global-contractor penalty -----------------------------------

SPANISH_REQUIRED_PATTERN = js_re(r"\bspanish\s+(proficiency|required|language)\b")
GIG_PAYMENT_PATTERN = js_re(r"\b(paypal\s+or\s+airtm|airtm|independent\s+contractor\s*\/\s*project[\s-]?based)\b")
US_CLIENT_PATTERN = js_re(r"\b(us[\s-]?based\s+client|u\.s\.[\s-]?based\s+client)\b")
CONTRACT_GIG_PATTERN = js_re(r"\bcontract\s+assignments?\s+require\s+fixed\s+weekly\s+hours\b")
# Known gig/contractor platforms that match developers with US clients — not genuine Brazilian jobs
GIG_COMPANY_PATTERN = js_re(r"\b(turing|toptal|lemon\.io|arc\.dev|andela|deel|remote\.com|gun\.io)\b")


def gig_penalty(description: str, company: str) -> Adjustment:
    rule = "gig_platform"
    if GIG_COMPANY_PATTERN.search(company):
        return Adjustment(rule, -80, "known gig platform company")
    if SPANISH_REQUIRED_PATTERN.search(description):
        return Adjustment(rule, -120, "spanish required")
    if GIG_PAYMENT_PATTERN.search(description):
        return Adjustment(rule, -120, "gig payment method")
    if US_CLIENT_PATTERN.search(description) and CONTRACT_GIG_PATTERN.search(description):
        return Adjustment(rule, -60, "US-based client contract assignments")
    return _none(rule)


# --- Work authorization / visa restriction penalty ----------------------

WORK_AUTH_HARD_PATTERN = js_re(
    r"\b(must\s+be\s+authorized?\s+to\s+work\s+in|authorized?\s+to\s+work\s+in\s+the|right\s+to\s+work\s+in(\s+the)?"
    r"|eligible\s+to\s+work\s+in(\s+the)?|work\s+authorization\s+required|work\s+permit\s+required"
    r"|must\s+hold\s+a\s+(valid\s+)?(work\s+)?visa|requires?\s+work\s+authorization|lawfully\s+authorized?\s+to\s+work)\b"
)
CITIZENSHIP_PATTERN = js_re(
    r"\b(us\s+citizen(ship)?(\s+required| only)?|u\.s\.\s+citizen(ship)?|permanent\s+resident(s)?\s+(only|required)"
    r"|citizens?\s+and\s+permanent\s+residents?\s+only|must\s+be\s+a\s+(us|u\.s\.)\s+(citizen|resident|national)"
    r"|green\s+card\s+required|ead\s+card|security\s+clearance\s+required)\b"
)
NO_SPONSORSHIP_PATTERN = js_re(
    r"\b(no\s+visa?\s+sponsor(ship)?|sponsorship\s+(is\s+)?(not\s+(available|offered|provided)|unavailable)"
    r"|cannot\s+sponsor|we\s+(do\s+not|don'?t|are\s+unable\s+to)\s+sponsor|not\s+able\s+to\s+(provide|offer)\s+sponsor"
    r"|visa?\s+sponsorship\s+is\s+not)\b"
)
MUST_RESIDE_PATTERN = js_re(
    r"\b(must\s+(reside|live|be\s+(based|located|residing))\s+in(\s+the)?\s+(united\s+states|usa?|u\.s\.a?"
    r"|united\s+kingdom|uk|germany|australia|canada|france|netherlands|ireland)"
    r"|candidates?\s+must\s+be\s+(based|located)\s+in(\s+the)?\s+(us|uk|eu))\b"
)


def work_auth_penalty(description: str) -> Adjustment:
    rule = "work_authorization"
    if WORK_AUTH_HARD_PATTERN.search(description):
        return Adjustment(rule, -200, "local work authorization required")
    if CITIZENSHIP_PATTERN.search(description):
        return Adjustment(rule, -200, "citizenship or residency required")
    if MUST_RESIDE_PATTERN.search(description):
        return Adjustment(rule, -150, "must reside in a restricted country")
    if NO_SPONSORSHIP_PATTERN.search(description):
        return Adjustment(rule, -100, "no visa sponsorship")
    return _none(rule)


# --- Abroad eligibility (international market only) ---------------------

US_ONLY_PATTERN = js_re(
    r"\b(us[\s-]?only|usa[\s-]?only|u\.s\.[\s-]?only|united\s+states\s+only|us\s+residents?\s+only"
    r"|(based|located|reside|residing|live)\s+in\s+the\s+(us|u\.s\.|usa|united\s+states)"
    r"|within\s+the\s+(us|u\.s\.|usa|united\s+states)|401\s?\(?k\)?|1099|w-?2\s+(employee|employment|position|role|only))\b"
)
# Bare "anywhere"/"worldwide" are excluded: US postings use them in "anywhere in the US" or "customers worldwide"
OPEN_TO_BRAZIL_PATTERN = js_re(
    r"\b(latam|latin\s+america|south\s+america|brazil|brasil|nearshore|anywhere\s+in\s+the\s+world"
    r"|remote\s*[-(,]?\s*worldwide|worldwide\s+remote|globally\s+remote|independent\s+contractor"
    r"|contractor\s+(role|position|basis|agreement))\b"
)
US_LOCATION_PATTERN = js_re(r"\bunited\s+states\b|,\s*[A-Z]{2}$|\bbay\s+area\b|\bnew\s+york\s+city\b", flags="")


def abroad_eligibility(description: str, location: str) -> Adjustment:
    rule = "abroad_eligibility"
    open_to_brazil = OPEN_TO_BRAZIL_PATTERN.search(f"{description} {location}") is not None
    us_only = US_ONLY_PATTERN.search(description) is not None
    if open_to_brazil and not us_only:
        return Adjustment(rule, 50, "open to Brazil/LATAM")
    if open_to_brazil and us_only:
        return Adjustment(rule, 0, "open to Brazil but has US-only signals")
    if us_only:
        return Adjustment(rule, -150, "US-only signals")
    # A US-located "remote" job with no international signal is almost always US-only
    if US_LOCATION_PATTERN.search(location):
        return Adjustment(rule, -100, "US location with no international signal")
    return _none(rule)


# --- Work modality bonus -----------------------------------------------

REMOTE_PATTERN = js_re(r"\b(remoto|remote|100%?\s*remoto?|trabalho\s+remoto|home[\s-]?office)\b")
HYBRID_WORD_PATTERN = js_re(r"\b(h[íi]brid[oa]|hybrid)\b")
# Descriptions need work-model context: "aplicativos híbridos"/"hybrid apps" are mobile tech, not a schedule
HYBRID_SCHEDULE_PATTERN = js_re(
    r"\b(modelo|regime|formato|modalidade|trabalho|atua[çc][ãa]o|vaga|jornada)\s+(de\s+trabalho\s+)?(é\s+)?h[íi]brid[oa]\b"
    r"|\bh[íi]brid[oa]\s*[(:–-]"
    r"|\bhybrid\s+(work|working|model|role|position|schedule|setup|arrangement)\b|\(hybrid\)"
    r"|\b\d\s*x?\s*(dias?|vezes)\s+(na|por)\s+semana\b|\bdias?\s+presencia(l|is)\b"
    r"|\bdays?\s+(a|per)\s+week\s+(in|at)\s+the\s+office\b"
)
# "home office, escritório ou modelo híbrido" lets the candidate choose — not a hybrid requirement
FLEXIBLE_MODEL_PATTERN = js_re(
    r"\bou\s+(em\s+)?(um\s+)?(modelo\s+)?h[íi]brid[oa]\b|\bh[íi]brid[oa]\s+ou\b|\bor\s+hybrid\b|\bhybrid\s+or\b"
)
ONSITE_PATTERN = js_re(r"\b(presencial|on[\s-]?site|onsite)\b")
HOME_CITY_PATTERN = js_re(r"\bcuiab[aá]")


def work_modality(title: str, description: str, location: str) -> Adjustment:
    rule = "work_modality"
    # Natan lives in Cuiabá: hybrid or onsite there is as good as remote
    if HOME_CITY_PATTERN.search(location):
        return Adjustment(rule, 60, "home city (Cuiabá)")
    text = f"{title} {description} {location}"
    # Hybrid first: hybrid postings describe their remote days ("2 dias home office")
    hybrid_required = HYBRID_WORD_PATTERN.search(f"{title} {location}") is not None or (
        HYBRID_SCHEDULE_PATTERN.search(description) is not None and FLEXIBLE_MODEL_PATTERN.search(description) is None
    )
    if hybrid_required:
        return Adjustment(rule, -300, "hybrid (excluded)")
    if REMOTE_PATTERN.search(text):
        return Adjustment(rule, 60, "remote")
    if ONSITE_PATTERN.search(text):
        return Adjustment(rule, -15, "onsite")
    return _none(rule)


# --- Location penalty (non-Brazilian, non-remote) ----------------------

BRAZIL_PATTERN = js_re(
    r"\b(brasil|brazil|são paulo|sao paulo|rio de janeiro|belo horizonte|curitiba|porto alegre|salvador|fortaleza"
    r"|recife|manaus|belém|belem|goiânia|goiania|campinas|florianópolis|florianopolis|vitória|vitoria|natal|maceió"
    r"|maceio|teresina|campo grande|joão pessoa|joao pessoa|aracaju|macapá|macapa|boa vista|palmas|porto velho"
    r"|rio branco|sp|rj|mg|rs|pr|sc|ba|ce|pe|am|pa|go|es|rn|pb|al|pi|ms|mt|df|to|ro|ac|ap|rr|ma|se)\b"
)
FOREIGN_COUNTRY_PATTERN = js_re(
    r"\b(united states|usa|u\.s\.a|new york|san francisco|london|united kingdom|uk|germany|deutschland|france|paris"
    r"|spain|españa|canada|toronto|vancouver|australia|sydney|melbourne|netherlands|amsterdam|sweden|stockholm"
    r"|portugal|lisbon|lisboa|argentina|buenos aires|chile|santiago|colombia|bogotá|bogota|mexico|méxico|india"
    r"|bangalore|mumbai|china|beijing|singapore|dubai|uae|japan|tokyo|israel|tel aviv|remote worldwide|worldwide"
    r"|anywhere|global)\b"
)


def location_penalty(title: str, description: str, location: str) -> Adjustment:
    rule = "foreign_location"
    if REMOTE_PATTERN.search(f"{title} {description} {location}"):
        return _none(rule)
    if BRAZIL_PATTERN.search(location):
        return _none(rule)
    if FOREIGN_COUNTRY_PATTERN.search(location):
        return Adjustment(rule, -30, "foreign location, not remote")
    return _none(rule)


# --- Stack mismatch penalty ---------------------------------------------
# Frontend/mobile can be any framework; the backend must be JavaScript/TypeScript or Python.

OFF_STACK_PATTERN = js_re(
    r"(^|[^a-z0-9]|asp)\.net\b|\bc#|\bjava\b|\bspring\s*boot\b|\bphp\b|\blaravel\b|\bruby\b|\brails\b|\bgolang\b"
    r"|\bdelphi\b|\babap\b|\bcobol\b"
)
ALLOWED_BACKEND_PATTERN = js_re(r"\b(node\.?js|node|nest\.?js|express\.?js|fastify|python|django|flask|fastapi)\b")
FULLSTACK_TITLE_PATTERN = js_re(r"\bfull[\s-]?stack\b")
BACKEND_TITLE_PATTERN = js_re(r"\bback[\s-]?end\b")
FRONT_TITLE_PATTERN = js_re(r"\b(front[\s-]?end|react|mobile|ios|android|flutter|angular|vue(\.?js)?|ui)\b")
# Platform/role niches that list JavaScript in the description but are not product development
OFF_ROLE_TITLE_PATTERN = js_re(
    r"\b(sharepoint|salesforce|servicenow|sitecore|power\s*(platform|apps|bi)|dynamics|sap|outsystems|low[\s-]?code"
    r"|rpa|qa|quality\s+assurance|tester|testes|devops|sre|dados|data\s+(engineer|analyst|scientist)|sales|vendas"
    r"|marketing|gtm|forward[\s-]deployed|fde|est[aá]gi(o|[aá]ri[oa])|intern(ship)?|trainee|graduate)\b"
)


def stack_mismatch(title: str, description: str) -> Adjustment:
    rule = "stack_mismatch"
    if OFF_STACK_PATTERN.search(title):
        return Adjustment(rule, -300, "off-stack title")
    if OFF_ROLE_TITLE_PATTERN.search(title):
        return Adjustment(rule, -300, "off-role title")
    fullstack = FULLSTACK_TITLE_PATTERN.search(title) is not None
    backend = BACKEND_TITLE_PATTERN.search(title) is not None
    if FRONT_TITLE_PATTERN.search(title) and not fullstack and not backend:
        return _none(rule)
    # Fullstack/generic titles often hide the backend language in the description ("Desenvolvedor Full Stack" + Java)
    if OFF_STACK_PATTERN.search(description) and not ALLOWED_BACKEND_PATTERN.search(f"{title} {description}"):
        return Adjustment(rule, -300, "off-stack backend in description")
    if backend and not fullstack:
        return Adjustment(rule, -50, "backend-only title")
    return _none(rule)


# --- Candidate requirements -----------------------------------------------
# ~4.7 years of experience; only required-years phrasing counts, and ranges ("3-7 years") start below 6

YEARS_REQUIRED_PATTERN = js_re(
    r"(?<!\d\s*(-|–|a|to)\s*)\b([6-9]|1\d)\s*\+?\s*(anos|years)\s+(ou\s+mais\s+)?(de\s+)?(experi[êe]ncia"
    r"|of\s+(professional\s+|hands-on\s+|relevant\s+|industry\s+)?experience)"
    r"|\b(m[íi]nimo|at\s+least|minimum\s+of)\s+(de\s+)?([6-9]|1\d)\s+(anos|years)"
    r"|\bexperi[êe]ncia\s+(m[íi]nima\s+)?de\s+([6-9]|1\d)\s*\+?\s*anos"
)
RESIDENCY_REQUIRED_PATTERN = js_re(
    r"\b(necess[áa]rio|obrigat[óo]rio|precisa|deve|ser)\s+(residir|morar)\s+(em|na|no|nas|nos)\s+(?!(o\s+)?bra[sz]il)"
)
# "Vagas abertas a PcD" is common and fine; only PcD-exclusive postings are out
PCD_EXCLUSIVE_TITLE_PATTERN = js_re(r"\b(pcd|pwd|pessoas?\s+com\s+defici[eê]ncia|people\s+with\s+disabilit(y|ies))\b")
PCD_EXCLUSIVE_DESCRIPTION_PATTERN = js_re(r"\bexclusiva(s|mente)?\s+(para|a)\s+(pcd|pessoas?\s+com\s+defici[eê]ncia)")


def requirements_penalty(title: str, description: str) -> Adjustment:
    rule = "candidate_requirements"
    if PCD_EXCLUSIVE_TITLE_PATTERN.search(title) or PCD_EXCLUSIVE_DESCRIPTION_PATTERN.search(description):
        return Adjustment(rule, -300, "PcD-exclusive posting")
    if YEARS_REQUIRED_PATTERN.search(description):
        return Adjustment(rule, -300, "6+ years of experience required")
    if RESIDENCY_REQUIRED_PATTERN.search(description):
        return Adjustment(rule, -300, "must reside outside Brazil")
    return _none(rule)


# --- Seniority bonus ---------------------------------------------------

PLENO_PATTERN = js_re(r"\bpleno\b")
# Title-only: in descriptions "mid" and "PL/SQL" are noise ("mid-sized company")
PLENO_TITLE_PATTERN = js_re(r"\bpl\b(?!\s*\/\s*sql)|\bmid(dle)?([\s-]?level)?\b|\bsemi[\s-]?s[êe]nior\b")
JUNIOR_PATTERN = js_re(r"\b(j[úu]nior|jr\.?|entry[\s-]?level|associate)\b")
SENIOR_PATTERN = js_re(r"\bs[êe]nior\b")


def seniority(title: str, description: str, market: Market) -> Adjustment:
    rule = "seniority"
    text = f"{title} {description}"
    if market == "brazil":
        if PLENO_PATTERN.search(text) or PLENO_TITLE_PATTERN.search(title):
            return Adjustment(rule, 60, "pleno/mid-level")
        if SENIOR_PATTERN.search(text):
            return Adjustment(rule, 0, "senior")
        if JUNIOR_PATTERN.search(text):
            return Adjustment(rule, 5, "junior")
        return _none(rule)
    # international: favor jr/entry-level, penalize senior
    if JUNIOR_PATTERN.search(text):
        return Adjustment(rule, 60, "junior/entry-level")
    if PLENO_PATTERN.search(text):
        return Adjustment(rule, 5, "pleno")
    if SENIOR_PATTERN.search(text):
        return Adjustment(rule, -30, "senior")
    return _none(rule)


# --- "React" disambiguation (avoid non-programming uses) ----------------

REACT_PATTERN = js_re(r"\breact\b")
REACT_POSITIVE = js_re(
    r"\b(component|hook|jsx|tsx|redux|next\.?js|state\s+management|frontend|front[\s-]?end|ui|web\s+app"
    r"|react\s*native|developer|engineer|typescript)\b"
)
REACT_NEGATIVE = js_re(r"\b(chemical\s+react|nuclear\s+react|emotional\s+react)\b")


def react_weight(text: str) -> float:
    has_positive = REACT_POSITIVE.search(text) is not None
    has_negative = REACT_NEGATIVE.search(text) is not None
    if has_positive and not has_negative:
        return 1
    if has_negative and not has_positive:
        return 0
    return 0.5
