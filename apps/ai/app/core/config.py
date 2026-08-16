from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    app_name: str = "CineSphere AI Service"
    app_version: str = "0.1.0"
    environment: str = "development"

    tmdb_base_url: str = "https://api.themoviedb.org/3"
    tmdb_api_key: str | None = Field(default=None)
    database_url: str = "postgresql://postgres:postgres@localhost:5432/cinesphere_ai"
    qdrant_url: str = "http://localhost:6333"


@lru_cache
def get_settings() -> Settings:
    return Settings()
