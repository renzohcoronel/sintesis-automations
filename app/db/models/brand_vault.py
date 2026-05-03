"""Modelos BrandVault + BrandVaultVersion: source-of-truth del Brand Vault en SQLite.

Tras `seed_brand_vaults_if_empty()` los `.md` en `brand_vaults/` son ficción
versionada (mismo patrón que prompts en F2.R7) — los cambios efectivos se hacen
via la UI y la reindexación de LanceDB parte del contenido en DB.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class BrandVault(Base):
    __tablename__ = "brand_vaults"

    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class BrandVaultVersion(Base):
    """Historial append-only de versiones del Brand Vault de un cliente."""

    __tablename__ = "brand_vault_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    edited_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    edited_by: Mapped[str | None] = mapped_column(String(100), default=None)
