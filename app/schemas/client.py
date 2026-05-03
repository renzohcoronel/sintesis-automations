"""Schemas Pydantic para Client y OKR.

`active_platforms` y `pillars` se removieron: las plataformas ahora vienen del
`ServicePlan` asignado al cliente, y la noción de pilares (distribución
estratégica) se reintroducirá como parte de `cycle_focus` (input por ciclo).
"""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class OKRRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    objective: str
    key_result: str
    target_value: float | None
    current_value: float | None
    unit: str
    quarter: str
    is_active: bool


class OKRCreate(BaseModel):
    objective: str
    key_result: str
    target_value: float | None = None
    current_value: float | None = None
    unit: str
    quarter: str
    is_active: bool = True


class ClientRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    name: str
    notion_page_id: str
    is_active: bool
    service_plan_id: int
    created_at: datetime


SLUG_PATTERN = r"^[a-z0-9][a-z0-9-]{0,49}$"


class ClientCreate(BaseModel):
    slug: str = Field(min_length=1, max_length=50, pattern=SLUG_PATTERN)
    name: str = Field(min_length=1, max_length=200)
    notion_page_id: str = ""
    is_active: bool = True
    service_plan_id: int = Field(gt=0)


class ClientUpdate(BaseModel):
    """Edición de un cliente existente: el slug es inmutable (path del brand vault)."""

    name: str = Field(min_length=1, max_length=200)
    notion_page_id: str = ""
    service_plan_id: int = Field(gt=0)


class OKRProgress(BaseModel):
    okr_id: int
    objective: str
    key_result: str
    target_value: float | None
    current_value: float | None
    progress_pct: float | None
    unit: str
    quarter: str
    period_start: date | None = None
    period_end: date | None = None
