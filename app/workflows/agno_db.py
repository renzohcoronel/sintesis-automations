"""Factory de la DB de Agno.

Agno persiste sus propias tablas (sessions, traces, spans, metrics, etc.) y
**debe estar desacoplada de la DB principal de la app** — puede compartir el
motor (ambas SQLite o ambas Postgres) pero apunta a otra base/archivo.

Selección por URL scheme. Hoy soportadas: ``sqlite``, ``postgresql``. Para
agregar otro backend (mysql, mongo, redis...) basta extender ``_BACKENDS`` con
el factory que importa el driver correspondiente; la dep opcional se reporta
como ``ConfigurationError`` con instrucciones claras.
"""

from __future__ import annotations

from collections.abc import Callable

from agno.db.base import BaseDb

from app.config import settings
from app.core.exceptions import ConfigurationError


def _build_sqlite(url: str) -> BaseDb:
    from agno.db.sqlite import SqliteDb

    return SqliteDb(db_url=url)


def _build_postgres(url: str) -> BaseDb:
    try:
        from agno.db.postgres import PostgresDb
    except ImportError as exc:  # pragma: no cover - dep opcional
        raise ConfigurationError(
            "Driver de Postgres no instalado. Instalá `psycopg[binary]` "
            "(o `psycopg2-binary`) para usar AGNO_DATABASE_URL=postgresql://..."
        ) from exc

    return PostgresDb(db_url=url)


_BACKENDS: dict[str, Callable[[str], BaseDb]] = {
    "sqlite": _build_sqlite,
    "sqlite+pysqlite": _build_sqlite,
    "postgresql": _build_postgres,
    "postgresql+psycopg": _build_postgres,
    "postgresql+psycopg2": _build_postgres,
    "postgres": _build_postgres,
}


def _scheme(url: str) -> str:
    return url.split("://", 1)[0].lower() if "://" in url else ""


def build_agno_db() -> BaseDb:
    """Construye la DB de Agno según ``settings.AGNO_DATABASE_URL``.

    Invariante: la URL **no** puede coincidir con ``settings.DATABASE_URL``.
    Agno crea/migra sus propias tablas; mezclarlas con las nuestras complica
    los autogenerate de Alembic y el reset de la app.
    """
    url = settings.AGNO_DATABASE_URL.strip()
    if not url:
        raise ConfigurationError("AGNO_DATABASE_URL no configurado")
    if url == settings.DATABASE_URL.strip():
        raise ConfigurationError(
            "AGNO_DATABASE_URL no puede apuntar a la misma DB que DATABASE_URL "
            "— Agno debe estar desacoplado (mismo motor OK, otra base/archivo)."
        )

    scheme = _scheme(url)
    factory = _BACKENDS.get(scheme)
    if factory is None:
        supported = ", ".join(sorted({s.split("+", 1)[0] for s in _BACKENDS}))
        raise ConfigurationError(
            f"Scheme no soportado para AGNO_DATABASE_URL: {scheme!r}. "
            f"Soportados: {supported}."
        )
    db: BaseDb = factory(url)
    return db
