"""FastAPI dependencies y helpers compartidos por las rutas UI."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from pathlib import Path

from fastapi import Depends, HTTPException, Request
from fastapi.templating import Jinja2Templates
from jinja2 import Environment, FileSystemLoader
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.db.models.user import User
from app.db.repositories import user_repo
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


def _reject_unauthenticated(request: Request) -> HTTPException:
    """Construye la HTTPException correcta para 'sesión faltante'.

    HTMX (header `HX-Request: true`) → 401 + `HX-Redirect`. El runtime de
    HTMX 1.9 navega al ver ese header. HTML normal → 303 + `Location`.
    Browser respeta el redirect en ambos casos.
    """
    next_path = request.url.path
    if request.url.query:
        next_path = f"{next_path}?{request.url.query}"
    target = f"/login?next={next_path}"
    if request.headers.get("HX-Request"):
        return HTTPException(status_code=401, headers={"HX-Redirect": target})
    return HTTPException(status_code=303, headers={"Location": target})


def get_current_user(
    request: Request, db: Session = Depends(get_db)
) -> User:
    """Resuelve el user logueado o bloquea con 303/401.

    Diseñado para usarse en `APIRouter(dependencies=[Depends(get_current_user)])`
    a nivel router-level, dejando `/login`, `/logout`, `/health*` y `/static/*`
    como rutas públicas (sus routers no la declaran).
    """
    raw = request.session.get("user_id") if hasattr(request, "session") else None
    if not isinstance(raw, int):
        raise _reject_unauthenticated(request)

    user = user_repo.get_by_id(db, raw)
    if user is None or not user.is_active:
        # Sesión apunta a un user borrado o desactivado: limpiamos y expulsamos.
        with contextlib.suppress(AssertionError, KeyError):
            request.session.clear()
        raise _reject_unauthenticated(request)

    return user


def get_optional_user(
    request: Request, db: Session = Depends(get_db)
) -> User | None:
    """Variante no bloqueante. Para `/login`, que muestra info distinta si el
    user ya viene autenticado, sin redireccionar."""
    raw = request.session.get("user_id") if hasattr(request, "session") else None
    if not isinstance(raw, int):
        return None
    user = user_repo.get_by_id(db, raw)
    if user is None or not user.is_active:
        return None
    return user


__all__ = [
    "Depends",
    "field_errors",
    "first_error_message",
    "get_current_user",
    "get_db",
    "get_optional_user",
    "templates",
]
