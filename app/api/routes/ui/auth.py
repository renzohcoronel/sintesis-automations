"""Rutas públicas de autenticación: login + logout.

Este router NO declara `dependencies=[Depends(get_current_user)]` — es la
única vía de entrada para usuarios anónimos. El resto de los routers UI
sí la declaran (Unit 4 del plan de auth).
"""

from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.deps import (
    Depends,
    first_error_message,
    get_db,
    get_optional_user,
    templates,
)
from app.core.logging import get_logger
from app.core.security import verify_password
from app.db.models.user import User
from app.db.repositories import user_repo
from app.schemas.auth import LoginRequest

logger = get_logger(__name__)
router = APIRouter()


def _safe_next(raw: str | None) -> str:
    """Sanitiza el `next` param para evitar open redirects.

    Solo permite paths internos (empiezan con `/` y no contienen `//`, `:`).
    Cualquier otra cosa cae al dashboard.
    """
    if not raw:
        return "/"
    if not raw.startswith("/"):
        return "/"
    if raw.startswith("//"):
        return "/"
    if ":" in raw:
        return "/"
    return raw


@router.get("/login", response_class=HTMLResponse)
def login_form(
    request: Request,
    next: str = "",
    user: User | None = Depends(get_optional_user),
) -> Response:
    if user is not None:
        return RedirectResponse(url=_safe_next(next), status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="auth/login.html",
        context={
            "next": _safe_next(next) if next else "",
            "form_error": None,
            "values": {"email": ""},
        },
    )


@router.post("/login", response_class=HTMLResponse)
def login_submit(
    request: Request,
    email: str = Form(""),
    password: str = Form(""),
    next: str = Form(""),
    db: Session = Depends(get_db),
) -> Response:
    redirect_target = _safe_next(next)

    try:
        payload = LoginRequest(email=email.strip().lower(), password=password)
    except ValidationError as exc:
        # Mismo mensaje genérico que credenciales inválidas para no filtrar si
        # el email existe o si el shape estaba mal.
        logger.info("login_validation_failed", error=first_error_message(exc))
        return _login_error(request, email, redirect_target)

    user = user_repo.get_by_email(db, payload.email)
    if user is None:
        logger.info("login_unknown_email", email=payload.email)
        return _login_error(request, email, redirect_target)
    if not user.is_active:
        logger.info("login_inactive_user", user_id=user.id)
        return _login_error(request, email, redirect_target)
    if not verify_password(payload.password, user.password_hash):
        logger.info("login_bad_password", user_id=user.id)
        return _login_error(request, email, redirect_target)

    request.session["user_id"] = user.id
    user_repo.update_last_login(db, user)
    logger.info("login_success", user_id=user.id, email=user.email)
    return RedirectResponse(url=redirect_target, status_code=303)


def _login_error(
    request: Request, email: str, next_target: str
) -> Response:
    return templates.TemplateResponse(
        request=request,
        name="auth/login.html",
        context={
            "next": next_target if next_target != "/" else "",
            "form_error": "Credenciales inválidas.",
            "values": {"email": email},
        },
        status_code=422,
    )


@router.post("/logout")
def logout_submit(request: Request) -> Response:
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)


@router.get("/logout")
def logout_get(request: Request) -> Response:
    # Permitir logout via link directo (navbar) además de form POST.
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)
