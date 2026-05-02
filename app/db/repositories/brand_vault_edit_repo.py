"""Repositorio de BrandVaultEdit."""

from __future__ import annotations

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.db.models.brand_vault_edit import BrandVaultEdit


def create_pending(
    db: Session,
    *,
    client_id: int,
    content_hash: str,
    content_size_bytes: int,
) -> BrandVaultEdit:
    edit = BrandVaultEdit(
        client_id=client_id,
        content_hash=content_hash,
        content_size_bytes=content_size_bytes,
        indexing_status="indexing",
    )
    db.add(edit)
    db.commit()
    db.refresh(edit)
    return edit


def mark_ready(db: Session, edit_id: int, *, chunks_indexed: int) -> BrandVaultEdit | None:
    edit = db.get(BrandVaultEdit, edit_id)
    if edit is None:
        return None
    edit.indexing_status = "ready"
    edit.chunks_indexed = chunks_indexed
    edit.indexing_error = None
    db.commit()
    db.refresh(edit)
    return edit


def mark_failed(db: Session, edit_id: int, *, error: str) -> BrandVaultEdit | None:
    edit = db.get(BrandVaultEdit, edit_id)
    if edit is None:
        return None
    edit.indexing_status = "failed"
    edit.indexing_error = error[:1000]
    db.commit()
    db.refresh(edit)
    return edit


def list_by_client(db: Session, client_id: int, *, limit: int = 20) -> list[BrandVaultEdit]:
    stmt = (
        select(BrandVaultEdit)
        .where(BrandVaultEdit.client_id == client_id)
        .order_by(desc(BrandVaultEdit.edited_at))
        .limit(limit)
    )
    return list(db.execute(stmt).scalars())


def get_latest(db: Session, client_id: int) -> BrandVaultEdit | None:
    stmt = (
        select(BrandVaultEdit)
        .where(BrandVaultEdit.client_id == client_id)
        .order_by(desc(BrandVaultEdit.edited_at))
        .limit(1)
    )
    return db.execute(stmt).scalar_one_or_none()
