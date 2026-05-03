"""FastAPI dependencies y helpers compartidos por las rutas UI."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from fastapi import Depends
from fastapi.templating import Jinja2Templates
from jinja2 import Environment, FileSystemLoader
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.db.session import SessionLocal

_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
_env = Environment(
    loader=FileSystemLoader(str(_TEMPLATES_DIR)),
    autoescape=True,
)
templates = Jinja2Templates(env=_env)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def first_error_message(exc: ValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "validación falló"
    first = errors[0]
    loc = ".".join(str(p) for p in first.get("loc", ()))
    msg = first.get("msg", "valor inválido")
    return f"{loc}: {msg}" if loc else msg


def field_errors(exc: ValidationError) -> dict[str, str]:
    out: dict[str, str] = {}
    for err in exc.errors():
        loc = ".".join(str(p) for p in err.get("loc", ()))
        if loc:
            out[loc] = err.get("msg", "valor inválido")
    return out


__all__ = ["Depends", "field_errors", "first_error_message", "get_db", "templates"]
