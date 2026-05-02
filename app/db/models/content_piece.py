"""Modelo ContentPiece: cada pieza generada en un cycle, con su status y violations."""

from __future__ import annotations

from datetime import date as date_type
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Date, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.content_cycle import ContentCycle


class ContentPiece(Base):
    __tablename__ = "content_pieces"

    id: Mapped[int] = mapped_column(primary_key=True)
    cycle_id: Mapped[int] = mapped_column(ForeignKey("content_cycles.id"), index=True)

    # Campos estructurales (no editables desde UI en MVP).
    date: Mapped[date_type] = mapped_column(Date)
    platform: Mapped[str] = mapped_column(String(20))
    pillar: Mapped[str] = mapped_column(String(20))
    format: Mapped[str] = mapped_column(String(20))
    theme: Mapped[str] = mapped_column(String(200))
    title: Mapped[str | None] = mapped_column(String(200), default=None)

    # Campos LLM (editables vía HITL).
    copy: Mapped[str | None] = mapped_column(Text, default=None)
    cta: Mapped[str | None] = mapped_column(Text, default=None)
    hashtags: Mapped[list[str]] = mapped_column(JSON, default=list)
    design_notes: Mapped[str | None] = mapped_column(Text, default=None)

    # Status + violations + metadata HITL.
    status: Mapped[str] = mapped_column(String(30), default="borrador_ia")
    violations: Mapped[list[str]] = mapped_column(JSON, default=list)
    manual_override_reason: Mapped[str | None] = mapped_column(Text, default=None)
    overridden_violations: Mapped[list[str] | None] = mapped_column(JSON, default=None)
    validators_rules_hash: Mapped[str | None] = mapped_column(String(64), default=None)

    # Notion sync (manual desde UI; F2.R10).
    notion_page_id: Mapped[str | None] = mapped_column(String(100), default=None)
    notion_synced_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    cycle: Mapped[ContentCycle] = relationship(back_populates="pieces")
