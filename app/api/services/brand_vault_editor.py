"""Servicio de edición y reindex del Brand Vault.

Escritura síncrona a disco + reindex en background con tracking de status en
`brand_vault_edits`. La escritura es local-only (bind 127.0.0.1).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from app.core.logging import get_logger
from app.db.repositories import brand_vault_edit_repo
from app.db.session import SessionLocal
from app.knowledge.vault_indexer import index_brand_vault

logger = get_logger(__name__)

BRAND_VAULTS_DIR = Path("brand_vaults")
MAX_CONTENT_BYTES = 500 * 1024  # 500 KB


class BrandVaultEditError(Exception):
    """Error de validación o IO al guardar el Brand Vault."""


def vault_path(client_slug: str) -> Path:
    """Path del brand vault con containment dentro de brand_vaults/."""
    base = BRAND_VAULTS_DIR.resolve()
    target = (BRAND_VAULTS_DIR / f"{client_slug}.md").resolve()
    if not str(target).startswith(str(base) + "/") and target != base:
        raise BrandVaultEditError("Path traversal detectado")
    return target


def read_vault(client_slug: str) -> str:
    path = vault_path(client_slug)
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def save_vault(client_slug: str, content: str) -> tuple[Path, str, int]:
    """Escribe el contenido a disco y devuelve (path, hash, size_bytes).

    Valida tamaño y normaliza newlines. La indexación se dispara aparte.
    """
    encoded = content.encode("utf-8")
    if len(encoded) > MAX_CONTENT_BYTES:
        raise BrandVaultEditError(
            f"El Brand Vault excede {MAX_CONTENT_BYTES} bytes "
            f"(tiene {len(encoded)})."
        )
    if not content.strip():
        raise BrandVaultEditError("El Brand Vault no puede estar vacío.")

    path = vault_path(client_slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path, content_hash(content), len(encoded)


def reindex_in_background(*, edit_id: int, client_slug: str, source_path: str) -> None:
    """Background entry point: re-indexa el Brand Vault y actualiza el edit row."""
    db = SessionLocal()
    try:
        chunks = index_brand_vault(client_slug, source_path)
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
