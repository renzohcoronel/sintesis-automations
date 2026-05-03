"""Repositorio AppSettings: KV plano con tolerancia a tabla ausente.

Las funciones de lectura envuelven `OperationalError` para que la app levante
incluso si Alembic no se aplicó todavía (bootstrap path documentado en
CLAUDE.md). En ese escenario, devuelven `None`/`{}` y el caller trata el
valor como "no configurado" (no hay env fallback — SQLite es source-of-truth).
"""

from __future__ import annotations

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.models.app_settings import AppSettings

logger = get_logger(__name__)


def get(db: Session, name: str) -> str | None:
    """Devuelve el value de la clave o None si no existe (o tabla ausente)."""
    try:
        row = db.get(AppSettings, name)
    except OperationalError as exc:
        logger.warning(
            "app_settings_table_missing",
            key=name,
            reason="corré `alembic upgrade head`",
            error=str(exc),
        )
        db.rollback()
        return None
    return row.value if row is not None else None


def get_all(db: Session) -> dict[str, str]:
    """Devuelve todas las settings como dict. Vacío si tabla ausente."""
    try:
        rows = db.query(AppSettings).all()
    except OperationalError as exc:
        logger.warning(
            "app_settings_table_missing",
            reason="corré `alembic upgrade head`",
            error=str(exc),
        )
        db.rollback()
        return {}
    return {row.name: row.value for row in rows}


def upsert(db: Session, *, name: str, value: str) -> AppSettings:
    """Inserta o actualiza una setting. Persiste empty string si caller lo pide
    (significa "sin valor configurado" — equivalente a row ausente)."""
    existing = db.get(AppSettings, name)
    if existing is None:
        row = AppSettings(name=name, value=value)
        db.add(row)
        db.commit()
        db.refresh(row)
        return row
    existing.value = value
    db.commit()
    db.refresh(existing)
    return existing
