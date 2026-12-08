from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str
    api_key: SecretStr = Field(min_length=16)
    openrouter_api_key: SecretStr | None = None
    cors_origins: str = ""

    # Tunables mirrored from jobs-scraper-ai/lib/config.ts
    # gemini-2.0-flash-001 was removed from OpenRouter (404); 2.5-flash-lite is the cheapest Gemini available
    ai_model: str = "google/gemini-2.5-flash-lite"
    ai_max_tokens: int = 400
    ai_timeout_ms: int = 15000
    ai_temperature: float = 0.3
    ai_top_n: int = 5
    openrouter_url: str = "https://openrouter.ai/api/v1/chat/completions"
    max_brazil_jobs: int = 20
    max_abroad_jobs: int = 20
    # US-only signals usually sit in the benefits section at the end; the scraper scores the first 5000 chars
    description_max_chars: int = 5000

    @property
    def ai_enabled(self) -> bool:
        return bool(self.openrouter_api_key and self.openrouter_api_key.get_secret_value())

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
