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
    cors_origins: str = ""

    ai_model: str = "google/gemini-2.5-flash-lite"
    ai_max_tokens: int = 400
    ai_timeout_ms: int = 10000
    ai_concurrency: int = Field(default=5, ge=1)
    ai_temperature: float = 0.3
    ai_top_n: int = 5
    openrouter_url: str = "https://openrouter.ai/api/v1/chat/completions"
    max_brazil_jobs: int = 20
    max_abroad_jobs: int = 20
    description_max_chars: int = 5000

    @field_validator("database_url")
    @classmethod
    def _driver_url(cls, url: str) -> str:
        return normalize_database_url(url)

    @property
    def ai_enabled(self) -> bool:
        return bool(self.openrouter_api_key and self.openrouter_api_key.get_secret_value())

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
