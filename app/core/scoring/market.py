"""Market split, ported from isBrazilLocation in jobs-scraper-ai/api/collect.ts (the production list)."""

import regex

from app.core.scoring.rules import Market

_BRAZIL_LOCATION = regex.compile(
    "brazil|brasil|são paulo|sao paulo|rio de janeiro|curitiba|belo horizonte|brasília|brasilia|recife|salvador"
    "|fortaleza|porto alegre|florianópolis|florianopolis|campinas|goiânia|goiania|manaus|belém|belem|vitória"
    "|joão pessoa|joao pessoa|natal|maceió|maceio"
)


def detect_market(location: str) -> Market:
    return "brazil" if _BRAZIL_LOCATION.search(location.lower()) else "international"
