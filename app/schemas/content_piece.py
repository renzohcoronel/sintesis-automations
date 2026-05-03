"""Schemas Pydantic del Team de Calendarización."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from app.core.types import ContentFormat, Platform


class ContentPiece(BaseModel):
    date: date
    platform: Platform
    pillar: str  # tag categórico libre, sin Literal — el catálogo lo define el cliente y/o el ciclo
    format: ContentFormat
    theme: str
    copy: str | None = None  # type: ignore[assignment]  # Pydantic v2: shadows BaseModel.copy()
    hashtags: list[str] = Field(default_factory=list)
    cta: str | None = None
    design_notes: str | None = None
    title: str | None = None  # naming convention `YYYYMMDD_CLIENTE_PILAR_FORMATO`


class CopyContent(BaseModel):
    """Solo los campos editables que produce el Copy Generator (single o batch).

    Los planning fields (`date`, `platform`, `pillar`, `format`, `theme`) viven
    en el skeleton y se re-pinean en código — el LLM no puede modificarlos.
    `skeleton_id` mapea de vuelta a la skeleton original por índice.
    """

    skeleton_id: int = Field(ge=0)
    copy: str  # type: ignore[assignment]  # Pydantic v2: shadows BaseModel.copy()
    cta: str | None = None
    hashtags: list[str] = Field(default_factory=list)
    design_notes: str | None = None


class BatchCopyOutput(BaseModel):
    """Output del Copy Batch Generator: copies coherentes para todas las piezas
    de la quincena en una sola pasada del LLM."""

    contents: list[CopyContent] = Field(min_length=0, max_length=100)


class CycleOutput(BaseModel):
    cycle_id: int
    pieces: list[ContentPiece]
    notion_page_url: str | None = None
    requires_manual_review: list[ContentPiece] = Field(default_factory=list)
