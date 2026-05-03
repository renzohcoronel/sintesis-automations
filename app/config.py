"""Settings con pydantic-settings."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="allow",
    )

    APP_ENV: str = "development"
    DATABASE_URL: str = "sqlite:///./data/app.db"
    LOG_LEVEL: str = "INFO"

    ANTHROPIC_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    OPENROUTER_API_KEY: str = ""

    NOTION_TOKEN: str = ""
    NOTION_DB_CLIENTS: str = ""
    NOTION_DB_CONTENT_GRID: str = ""
    NOTION_DB_TRENDS: str = ""
    NOTION_DB_COMMERCIAL_DATES: str = ""

    LANCEDB_PATH: str = "./data/lancedb"


settings = Settings()
