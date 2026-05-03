"""Loader y seed del Brand Vault desde SQLite (source-of-truth).

La tabla `brand_vaults` es la fuente de verdad. Los `.md` en `brand_vaults/` son
ficción versionada — solo se usan en el seed inicial. Cualquier consumer
(validators, coordinator, UI, reindex) debe leer via este módulo, no via disco.

Mismo patrón que `app/core/prompts.py:seed_prompts_if_empty` para prompts.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.repositories import brand_vault_repo, client_repo
from app.db.session import SessionLocal
from app.knowledge.brand_vault_parser import (
    BrandRules,
    BrandVault,
    parse_brand_vault,
)

logger = get_logger(__name__)

BRAND_VAULTS_DIR = Path("brand_vaults")


def load_brand_vault(
    db: Session, *, client_id: int, client_slug: str
) -> BrandVault | None:
    """Lee el contenido del Brand Vault desde DB y lo parsea."""
    content = brand_vault_repo.get_content(db, client_id)
    if content is None:
        return None
    return parse_brand_vault(content, client_slug)


def load_brand_rules(
    db: Session, *, client_id: int, client_slug: str
) -> BrandRules:
    """Atajo: devuelve solo las reglas duras del Brand Vault del cliente.

    Si el cliente no tiene Brand Vault en DB devuelve `BrandRules()` vacío
    (el coordinator y los validators ya manejan el caso vacío).
    """
    vault = load_brand_vault(db, client_id=client_id, client_slug=client_slug)
    return vault.rules if vault is not None else BrandRules()


def seed_brand_vaults_if_empty() -> int:
    """Importa los `.md` de `brand_vaults/` si la tabla `brand_vaults` está vacía.

    Mapea cada archivo `{slug}.md` al `Client` con ese slug. Si el cliente no
    existe loggea y skipea — la falta de cliente no rompe el startup.

    Devuelve el número de Brand Vaults importados (0 si ya había datos).
    """
    if not BRAND_VAULTS_DIR.exists():
        return 0
    db = SessionLocal()
    try:
        if brand_vault_repo.count(db) > 0:
            return 0
        imported = 0
        for md_file in sorted(BRAND_VAULTS_DIR.glob("*.md")):
            slug = md_file.stem
            client = client_repo.get_by_slug(db, slug)
            if client is None:
                logger.warning(
                    "brand_vault_seed_orphan",
                    slug=slug,
                    reason="no client with this slug — skipping",
                )
                continue
            content = md_file.read_text(encoding="utf-8")
            brand_vault_repo.upsert(db, client_id=client.id, content=content)
            imported += 1
        return imported
    finally:
        db.close()
