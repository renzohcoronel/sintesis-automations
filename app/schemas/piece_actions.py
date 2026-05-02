"""Schemas Pydantic para las acciones HITL sobre piezas (override + edit)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class OverrideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=20, max_length=500)


class EditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    copy: str | None = None  # type: ignore[assignment]  # Pydantic v2: shadows BaseModel.copy()
    cta: str | None = None
    hashtags: list[str] = Field(default_factory=list)
    design_notes: str | None = None
