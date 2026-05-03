"""UI de Users: lista + CRUD + self-service password.

Sin roles — cualquier user activo puede crear / editar / desactivar a otro.
Auto-desactivación bloqueada con un guard explícito (`id == current_user.id
and not is_active`). Borrado físico no — soft-disable preserva FK de
auditoría futura.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.deps import (
    Depends,
    field_errors,
    first_error_message,
    get_current_user,
    get_db,
    templates,
)
from app.core.logging import get_logger
from app.core.security import hash_password, verify_password
from app.db.models.user import User
from app.db.repositories import user_repo
from app.schemas.user import PasswordChange, UserCreate, UserUpdate

logger = get_logger(__name__)
router = APIRouter(dependencies=[Depends(get_current_user)])


def _form_values(
    *,
    email: str = "",
    full_name: str = "",
    is_active: bool = True,
) -> dict[str, Any]:
    return {
        "email": email,
        "full_name": full_name,
        "is_active": is_active,
    }


@router.get("/users", response_class=HTMLResponse)
def list_users(
    request: Request,
    created: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> HTMLResponse:
    users = user_repo.list_all(db)
    return templates.TemplateResponse(
        request=request,
        name="users/list.html",
        context={
            "users": users,
            "current_user": current_user,
            "flash_created": created,
        },
    )


@router.get("/users/new", response_class=HTMLResponse)
def new_user_form(
    request: Request,
    current_user: User = Depends(get_current_user),
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="users/form.html",
        context={
            "mode": "create",
            "current_user": current_user,
            "values": _form_values(),
            "form_error": None,
            "field_errors": {},
        },
    )


@router.post("/users", response_class=HTMLResponse)
def create_user(
    request: Request,
    email: str = Form(""),
    full_name: str = Form(""),
    password: str = Form(""),
    password_confirm: str = Form(""),
    is_active: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    values = _form_values(
        email=email.strip().lower(),
        full_name=full_name.strip(),
        is_active=bool(is_active),
    )

    if password != password_confirm:
        return _form_error_response(
            request,
            "create",
            current_user,
            values,
            "Los passwords no coinciden.",
            {"password_confirm": "no coincide"},
            422,
        )

    try:
        payload = UserCreate(
            email=values["email"],
            full_name=values["full_name"],
            password=password,
            is_active=values["is_active"],
        )
    except ValidationError as exc:
        return _form_error_response(
            request,
            "create",
            current_user,
            values,
            first_error_message(exc),
            field_errors(exc),
            422,
        )

    if user_repo.get_by_email(db, payload.email) is not None:
        return _form_error_response(
            request,
            "create",
            current_user,
            values,
            f"Ya existe un usuario con email '{payload.email}'.",
            {"email": "ya en uso"},
            409,
        )

    created = user_repo.create(
        db,
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        is_active=payload.is_active,
    )
    logger.info(
        "user_created_via_ui",
        user_id=created.id,
        email=created.email,
        by=current_user.id,
    )
    return RedirectResponse(url="/users?created=1", status_code=303)


@router.get("/users/{user_id}/edit", response_class=HTMLResponse)
def edit_user_form(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> HTMLResponse:
    user = user_repo.get_by_id(db, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail=f"User {user_id} no encontrado")
    return templates.TemplateResponse(
        request=request,
        name="users/form.html",
        context={
            "mode": "edit",
            "current_user": current_user,
            "target_user": user,
            "values": _form_values(
                email=user.email,
                full_name=user.full_name,
                is_active=user.is_active,
            ),
            "form_error": None,
            "field_errors": {},
        },
    )


@router.post("/users/{user_id}/edit", response_class=HTMLResponse)
def edit_user(
    user_id: int,
    request: Request,
    email: str = Form(""),
    full_name: str = Form(""),
    password: str = Form(""),
    password_confirm: str = Form(""),
    is_active: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    user = user_repo.get_by_id(db, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail=f"User {user_id} no encontrado")

    values = _form_values(
        email=email.strip().lower(),
        full_name=full_name.strip(),
        is_active=bool(is_active),
    )

    if user.id == current_user.id and not values["is_active"]:
        return _form_error_response(
            request,
            "edit",
            current_user,
            values,
            "No podés desactivarte a vos mismo.",
            {"is_active": "no podés desactivarte"},
            422,
            target_user=user,
        )

    if password and password != password_confirm:
        return _form_error_response(
            request,
            "edit",
            current_user,
            values,
            "Los passwords no coinciden.",
            {"password_confirm": "no coincide"},
            422,
            target_user=user,
        )

    try:
        payload = UserUpdate(
            email=values["email"],
            full_name=values["full_name"],
            is_active=values["is_active"],
            password=password if password else None,
        )
    except ValidationError as exc:
        return _form_error_response(
            request,
            "edit",
            current_user,
            values,
            first_error_message(exc),
            field_errors(exc),
            422,
            target_user=user,
        )

    if payload.email != user.email:
        clash = user_repo.get_by_email(db, payload.email)
        if clash is not None and clash.id != user.id:
            return _form_error_response(
                request,
                "edit",
                current_user,
                values,
                f"Ya existe un usuario con email '{payload.email}'.",
                {"email": "ya en uso"},
                409,
                target_user=user,
            )

    new_hash: str | None = None
    if payload.password_present() and payload.password is not None:
        new_hash = hash_password(payload.password)
    user_repo.update(
        db,
        user,
        email=payload.email,
        full_name=payload.full_name,
        is_active=payload.is_active,
        password_hash=new_hash,
    )
    logger.info(
        "user_updated_via_ui",
        user_id=user.id,
        password_changed=new_hash is not None,
        by=current_user.id,
    )
    return RedirectResponse(url="/users", status_code=303)


@router.post("/users/{user_id}/deactivate")
def deactivate_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    user = user_repo.get_by_id(db, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail=f"User {user_id} no encontrado")
    if user.id == current_user.id:
        raise HTTPException(
            status_code=409, detail="No podés desactivarte a vos mismo."
        )
    user_repo.set_active(db, user, is_active=False)
    logger.info(
        "user_deactivated_via_ui",
        user_id=user.id,
        by=current_user.id,
    )
    return RedirectResponse(url="/users", status_code=303)


@router.get("/me", response_class=HTMLResponse)
def me_form(
    request: Request,
    changed: bool = Query(False),
    current_user: User = Depends(get_current_user),
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="users/me.html",
        context={
            "current_user": current_user,
            "form_error": None,
            "field_errors": {},
            "flash_changed": changed,
        },
    )


@router.post("/me/password", response_class=HTMLResponse)
def change_my_password(
    request: Request,
    current_password: str = Form(""),
    new_password: str = Form(""),
    new_password_confirm: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    if not verify_password(current_password, current_user.password_hash):
        return _me_error(
            request, current_user, "Password actual incorrecto.",
            {"current_password": "incorrecto"}, 422,
        )
    if new_password != new_password_confirm:
        return _me_error(
            request, current_user, "Los nuevos passwords no coinciden.",
            {"new_password_confirm": "no coincide"}, 422,
        )
    try:
        payload = PasswordChange(
            current_password=current_password,
            new_password=new_password,
        )
    except ValidationError as exc:
        return _me_error(
            request, current_user, first_error_message(exc),
            field_errors(exc), 422,
        )

    user_repo.update(
        db,
        current_user,
        email=current_user.email,
        full_name=current_user.full_name,
        is_active=current_user.is_active,
        password_hash=hash_password(payload.new_password),
    )
    logger.info("user_password_changed_self", user_id=current_user.id)
    return RedirectResponse(url="/me?changed=1", status_code=303)


def _form_error_response(
    request: Request,
    mode: str,
    current_user: User,
    values: dict[str, Any],
    form_error: str,
    field_errors_dict: dict[str, str],
    status_code: int,
    *,
    target_user: User | None = None,
) -> Response:
    ctx: dict[str, Any] = {
        "mode": mode,
        "current_user": current_user,
        "values": values,
        "form_error": form_error,
        "field_errors": field_errors_dict,
    }
    if target_user is not None:
        ctx["target_user"] = target_user
    return templates.TemplateResponse(
        request=request,
        name="users/form.html",
        context=ctx,
        status_code=status_code,
    )


def _me_error(
    request: Request,
    current_user: User,
    form_error: str,
    field_errors_dict: dict[str, str],
    status_code: int,
) -> Response:
    return templates.TemplateResponse(
        request=request,
        name="users/me.html",
        context={
            "current_user": current_user,
            "form_error": form_error,
            "field_errors": field_errors_dict,
            "flash_changed": False,
        },
        status_code=status_code,
    )
