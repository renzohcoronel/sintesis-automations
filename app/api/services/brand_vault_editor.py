"""Servicio de edición y reindex del Brand Vault.

Source-of-truth: tabla `brand_vaults` en SQLite. NO escribe a disco — los `.md`
en `brand_vaults/` son ficción versionada usada solo en el seed inicial.
La reindexación de LanceDB parte del contenido en DB.
"""

from __future__ import annotations

import hashlib

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.repositories import brand_vault_edit_repo, brand_vault_repo, client_repo
from app.db.session import SessionLocal
from app.knowledge.vault_indexer import index_brand_vault

logger = get_logger(__name__)

MAX_CONTENT_BYTES = 500 * 1024  # 500 KB


class BrandVaultEditError(Exception):
    """Error de validación al guardar el Brand Vault."""


def read_vault(db: Session, client_slug: str) -> str:
    """Lee el contenido del Brand Vault desde DB. '' si no existe."""
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        return ""
    content = brand_vault_repo.get_content(db, client.id)
    return content or ""


def content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def save_vault(db: Session, client_slug: str, content: str) -> tuple[str, int]:
    """Persiste el Brand Vault en DB. Devuelve (sha256_hash, size_bytes).

    Valida tamaño y not-empty. La reindexación de LanceDB se dispara aparte
    via `reindex_in_background`.
    """
    encoded = content.encode("utf-8")
    if len(encoded) > MAX_CONTENT_BYTES:
        raise BrandVaultEditError(
            f"El Brand Vault excede {MAX_CONTENT_BYTES} bytes "
            f"(tiene {len(encoded)})."
        )
    if not content.strip():
        raise BrandVaultEditError("El Brand Vault no puede estar vacío.")

    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise BrandVaultEditError(f"Cliente '{client_slug}' no existe.")

    brand_vault_repo.upsert(db, client_id=client.id, content=content)
    return content_hash(content), len(encoded)


def reindex_in_background(*, edit_id: int, client_slug: str) -> None:
    """Background entry point: re-indexa LanceDB desde DB y actualiza el edit row."""
    db = SessionLocal()
    try:
        client = client_repo.get_by_slug(db, client_slug)
        if client is None:
            brand_vault_edit_repo.mark_failed(
                db, edit_id, error=f"Cliente '{client_slug}' no encontrado"
            )
            return
        content = brand_vault_repo.get_content(db, client.id)
        if content is None:
            brand_vault_edit_repo.mark_failed(
                db, edit_id, error="Brand Vault sin contenido en DB"
            )
            return
        chunks = index_brand_vault(client_slug, content)
        brand_vault_edit_repo.mark_ready(db, edit_id, chunks_indexed=chunks)
        logger.info(
            "brand_vault_reindex_ok",
            client_slug=client_slug,
            edit_id=edit_id,
            chunks=chunks,
        )
    except Exception as exc:  # noqa: BLE001
        brand_vault_edit_repo.mark_failed(db, edit_id, error=str(exc))
        logger.error(
            "brand_vault_reindex_failed",
            client_slug=client_slug,
            edit_id=edit_id,
            error=str(exc),
        )
    finally:
        db.close()
