"""Schemas Pydantic del Team de Calendarización."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from app.core.types import ContentFormat, Pillar, Platform


class ContentPiece(BaseModel):
    date: date
    platform: Platform
    pillar: Pillar | str
    format: ContentFormat
    theme: str
    copy: str | None = None  # type: ignore[assignment]  # Pydantic v2: shadows BaseModel.copy()
    hashtags: list[str] = Field(default_factory=list)
    cta: str | None = None
    design_notes: str | None = None
    title: str | None = None  # naming convention `YYYYMMDD_CLIENTE_PILAR_FORMATO`


class CycleOutput(BaseModel):
    cycle_id: int
    pieces: list[ContentPiece]
    notion_page_url: str | None = None
    requires_manual_review: list[ContentPiece] = Field(default_factory=list)
