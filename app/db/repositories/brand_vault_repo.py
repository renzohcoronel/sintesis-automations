"""Repositorio de BrandVault + BrandVaultVersion."""

from __future__ import annotations

import hashlib

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.db.models.brand_vault import BrandVault, BrandVaultVersion


def _hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def get_by_client_id(db: Session, client_id: int) -> BrandVault | None:
    return db.get(BrandVault, client_id)


def get_content(db: Session, client_id: int) -> str | None:
    row = db.get(BrandVault, client_id)
    return row.content if row is not None else None


def upsert(
    db: Session,
    *,
    client_id: int,
    content: str,
    edited_by: str | None = None,
) -> BrandVault:
    """Inserta o actualiza el Brand Vault del cliente.

    Cada update incrementa `version` y crea una row append-only en
    `brand_vault_versions` con el snapshot completo.
    """
    digest = _hash(content)
    existing = db.get(BrandVault, client_id)
    if existing is None:
        vault = BrandVault(
            client_id=client_id,
            content=content,
            content_hash=digest,
            version=1,
        )
        db.add(vault)
        db.flush()
        history = BrandVaultVersion(
            client_id=client_id,
            version=1,
            content=content,
            content_hash=digest,
            edited_by=edited_by,
        )
        db.add(history)
        db.commit()
        db.refresh(vault)
        return vault

    existing.version += 1
    existing.content = content
    existing.content_hash = digest
    history = BrandVaultVersion(
        client_id=client_id,
        version=existing.version,
        content=content,
        content_hash=digest,
        edited_by=edited_by,
    )
    db.add(history)
    db.commit()
    db.refresh(existing)
    return existing


def list_versions(
    db: Session, client_id: int, *, limit: int = 20
) -> list[BrandVaultVersion]:
    stmt = (
        select(BrandVaultVersion)
        .where(BrandVaultVersion.client_id == client_id)
        .order_by(desc(BrandVaultVersion.version))
        .limit(limit)
    )
    return list(db.execute(stmt).scalars())


def count(db: Session) -> int:
    return int(db.execute(select(func.count(BrandVault.client_id))).scalar_one())
