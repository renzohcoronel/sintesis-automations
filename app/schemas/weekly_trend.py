"""Schema de WeeklyTrend para validar el textarea del trigger manual."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class WeeklyTrend(BaseModel):
    """Tendencia semanal pasada como input opcional al trigger manual.

    `extra='ignore'` admite pasar payloads más ricos (ej: con `score`)
    sin romper el contrato; los campos no listados se ignoran.
    """

    model_config = ConfigDict(extra="ignore")

    keyword: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=2000)
    source_url: str | None = None
