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
    # Desacoplada de DATABASE_URL — mismo motor permitido, distinta base/archivo.
    # Schemes soportados: sqlite, postgresql.
    AGNO_DATABASE_URL: str = "sqlite:///./data/agno.db"
    LOG_LEVEL: str = "INFO"

    NOTION_TOKEN: str = ""
    NOTION_DB_CLIENTS: str = ""
    NOTION_DB_CONTENT_GRID: str = ""
    NOTION_DB_TRENDS: str = ""
    NOTION_DB_COMMERCIAL_DATES: str = ""

    LANCEDB_PATH: str = "./data/lancedb"

    # Firma de cookies de sesión. Generar con:
    #   python -c "import secrets; print(secrets.token_urlsafe(32))"
    # Rotarla invalida todas las sesiones existentes.
    SECRET_KEY: str = ""


settings = Settings()
