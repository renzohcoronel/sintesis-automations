"""Schemas Pydantic para Client y OKR."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWED_PLATFORMS: frozenset[str] = frozenset({"instagram", "facebook"})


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
    active_platforms: list[str]
    pillars: dict[str, float]
    created_at: datetime


class ClientCreate(BaseModel):
    slug: str = Field(min_length=1, max_length=50)
    name: str
    notion_page_id: str = ""
    is_active: bool = True
    active_platforms: list[str] = Field(default_factory=list)
    pillars: dict[str, float] = Field(default_factory=dict)

    @field_validator("active_platforms")
    @classmethod
    def _only_meta_platforms(cls, value: list[str]) -> list[str]:
        invalid = [p for p in value if p not in ALLOWED_PLATFORMS]
        if invalid:
            raise ValueError(
                f"active_platforms solo acepta {sorted(ALLOWED_PLATFORMS)}; "
                f"recibido: {invalid}"
            )
        return value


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
