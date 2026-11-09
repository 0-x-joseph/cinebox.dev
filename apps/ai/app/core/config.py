"""Application settings loaded from the environment."""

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

    app_name: str = "CineBox AI Service"
    app_version: str = "0.1.0"
    environment: str = "development"

    tmdb_base_url: str = "https://api.themoviedb.org/3"
    tmdb_api_key: str | None = Field(default=None)
    database_url: str = "postgresql://postgres:postgres@localhost:5432/cinebox_ai"
    redis_url: str = "redis://localhost:6379/0"
    gemini_api_key: str | None = Field(default=None)
    groq_api_key: str | None = Field(default=None)
    primary_llm_provider: str = Field(default="gemini")
    ai_service_secret: str = Field(default="dev-internal-secret-change-me-32bytes-min")
    hnsw_ef_search: int = Field(default=100)
    hnsw_iterative_scan: str = Field(default="relaxed_order")
    jit_poster_download_timeout_s: float = Field(default=0.8)
    jit_covers_budget_s: float = Field(default=1.5)
    jit_warmup_vision_model_on_startup: bool = Field(default=False)
    jit_rate_limit_per_minute: int = Field(default=30)
    jit_model_load_timeout_s: float = Field(default=120.0)
    jit_inflight_ttl_s: float = Field(default=300.0)
    chat_top_k: int = Field(default=30)
    chat_min_similarity: float = Field(default=0.40)
    chat_max_citations: int = Field(default=5)
    chat_min_pool: int = Field(default=10)


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings."""
    return Settings()
