"""Modelo ContentCycle."""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import Date as SADate
from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.client import Client
    from app.db.models.content_piece import ContentPiece


class ContentCycle(Base):
    __tablename__ = "content_cycles"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    cycle_start: Mapped[date] = mapped_column(SADate)
    cycle_end: Mapped[date] = mapped_column(SADate)
    status: Mapped[str] = mapped_column(String(30), default="draft")
    notion_page_id: Mapped[str] = mapped_column(String(100), default="")
    generated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    approved_by: Mapped[str | None] = mapped_column(String(100), default=None)

    client: Mapped[Client] = relationship(back_populates="cycles")
    pieces: Mapped[list[ContentPiece]] = relationship(
        back_populates="cycle", cascade="all, delete-orphan"
    )
