from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "CineSphere AI Service"
    app_version: str = "0.1.0"
    environment: str = "development"

    tmdb_base_url: str = "https://api.themoviedb.org/3"
    tmdb_api_key: str | None = Field(default=None)
    database_url: str = "postgresql://postgres:postgres@localhost:5432/cinesphere_ai"
    redis_url: str = "redis://localhost:6379/0"
    gemini_api_key: str | None = Field(default=None)
    groq_api_key: str | None = Field(default=None)
    primary_llm_provider: str = Field(default="gemini")
    ai_service_secret: str = Field(default="dev-internal-secret-change-me-32bytes-min")
    hnsw_ef_search: int = Field(default=100)
    hnsw_iterative_scan: str = Field(default="relaxed_order")


@lru_cache
def get_settings() -> Settings:
    return Settings()
