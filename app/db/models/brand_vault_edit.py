"""Modelo BrandVaultEdit: auditoría temporal de cambios al Brand Vault.

Cada save desde la UI crea una row con `indexing_status="indexing"` que el
background task transiciona a `"ready"` o `"failed"`. La columna
`edited_by` queda nullable hasta que se introduzca auth (Fase 2 R9).
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.client import Client


class BrandVaultEdit(Base):
    __tablename__ = "brand_vault_edits"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    edited_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    edited_by: Mapped[str | None] = mapped_column(String(100), default=None)
    content_hash: Mapped[str] = mapped_column(String(64))
    content_size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    indexing_status: Mapped[str] = mapped_column(String(20), default="indexing")
    indexing_error: Mapped[str | None] = mapped_column(Text, default=None)
    chunks_indexed: Mapped[int | None] = mapped_column(Integer, default=None)

    client: Mapped[Client] = relationship()
