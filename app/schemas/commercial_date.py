"""Schema de CommercialDate para validar el textarea opcional del trigger manual."""

from __future__ import annotations

from datetime import date as date_type

from pydantic import BaseModel, ConfigDict, Field


class CommercialDate(BaseModel):
    """Fecha comercial (effemerides, lanzamientos, fechas de campaña) opcional.

    `extra='ignore'` admite payloads más ricos (notas, audiencias, etc.) sin
    romper el contrato.
    """

    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=200)
    date: date_type
    type: str | None = Field(default=None, max_length=50)
