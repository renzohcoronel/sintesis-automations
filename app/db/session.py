"""Setup de la session de SQLAlchemy."""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings

engine: Engine = create_engine(
    settings.DATABASE_URL,
    echo=False,
    future=True,
    connect_args={"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {},
)

if settings.DATABASE_URL.startswith("sqlite"):
    # WAL es estado del archivo DB (persistente) — se setea una sola vez al engine init.
    with engine.connect() as _conn:
        _conn.execute(text("PRAGMA journal_mode=WAL"))
        _conn.commit()

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_conn: object, _connection_record: object) -> None:
        # foreign_keys y busy_timeout son estado de conexión: deben setearse per-connect.
        import sqlite3
        assert isinstance(dbapi_conn, sqlite3.Connection)
        conn = dbapi_conn
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")


SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: yields a transactional session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
