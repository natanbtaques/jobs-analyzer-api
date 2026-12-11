from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DRIVERLESS_PREFIXES = ("postgres://", "postgresql://")
SslMode = Literal["disable", "allow", "prefer", "require", "verify-ca", "verify-full"]


def normalize_database_url(url: str) -> str:
    """Point plain Postgres URLs (as Neon and most hosts give them) at the psycopg 3 driver."""
    for prefix in _DRIVERLESS_PREFIXES:
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", env_ignore_empty=True, extra="ignore")

    database_url: str
    database_sslmode: SslMode | None = None
    database_null_pool: bool = False
    api_key: SecretStr = Field(min_length=16)
    openrouter_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    cors_origins: str = ""

    # Free models only: the OpenRouter key has no credit, so a paid model answers 402
    openrouter_url: str = "https://openrouter.ai/api/v1/chat/completions"
    openrouter_model: str = "meta/muse-ember-1.1:free"
    openrouter_timeout_ms: int = 12000
    openrouter_reasoning_tokens: int = 1700
    gemini_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_ms: int = 8000
    gemini_max_attempts: int = Field(default=2, ge=1)
    ai_retry_delay_ms: int = 1000
    # Budget for one job across every provider and retry
    ai_timeout_ms: int = 20000
    ai_max_tokens: int = 400
    ai_concurrency: int = Field(default=5, ge=1)
    ai_temperature: float = 0.3
    ai_top_n: int = 5
    max_brazil_jobs: int = 20
    max_abroad_jobs: int = 20
    description_max_chars: int = 5000

    @field_validator("database_url")
    @classmethod
    def _driver_url(cls, url: str) -> str:
        return normalize_database_url(url)

    @property
    def ai_enabled(self) -> bool:
        keys = (self.openrouter_api_key, self.gemini_api_key)
        return any(key and key.get_secret_value() for key in keys)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
