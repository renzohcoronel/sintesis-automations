"""UI de Service Plans: lista + CRUD."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import (
    field_errors,
    first_error_message,
    get_current_user,
    get_db,
    templates,
)
from app.api.services.pagination import Paginator
from app.core.logging import get_logger
from app.db.models.service_plan import ServicePlan
from app.db.repositories import service_plan_repo
from app.schemas.service_plan import (
    VALID_FORMATS,
    VALID_PLATFORMS,
    ServicePlanCreate,
    ServicePlanUpdate,
    pieces_per_month_of,
    platforms_of,
)

logger = get_logger(__name__)
router = APIRouter(dependencies=[Depends(get_current_user)])

# per_page por defecto. Service plans crece muy poco (<10), pero paginamos por
# consistencia y dejamos al operador subir per_page si quiere ver todos.
PLANS_PER_PAGE = 20


def _parse_format_mix(raw: str) -> dict[str, dict[str, int]]:
    raw = raw.strip()
    if not raw:
        return {}
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON de format_mix inválido: {exc.msg}") from exc
    if not isinstance(loaded, dict):
        raise ValueError("format_mix debe ser un objeto JSON {plataforma: {formato: count}}")
    out: dict[str, dict[str, int]] = {}
    for platform, formats in loaded.items():
        if not isinstance(formats, dict):
            raise ValueError(f"format_mix['{platform}'] debe ser un objeto JSON")
        platform_clean: dict[str, int] = {}
        for fmt, count in formats.items():
            if not isinstance(count, int):
                raise ValueError(
                    f"format_mix['{platform}']['{fmt}'] debe ser entero (recibido: {count!r})"
                )
            platform_clean[fmt] = count
        out[str(platform)] = platform_clean
    return out


def _form_values(
    *,
    slug: str = "",
    name: str = "",
    format_mix: dict[str, dict[str, int]] | None = None,
    includes_copy: bool = True,
    is_active: bool = True,
) -> dict[str, Any]:
    return {
        "slug": slug,
        "name": name,
        "format_mix_json": json.dumps(format_mix or {}, indent=2, sort_keys=True),
        "includes_copy": includes_copy,
        "is_active": is_active,
    }


@router.get("/service-plans", response_class=HTMLResponse)
def list_plans(
    request: Request,
    page: int | None = Query(None, ge=1),
    per_page: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    total = db.execute(select(func.count(ServicePlan.id))).scalar_one()
    paginator = Paginator.build(
        page=page, per_page=per_page, total=int(total),
        default_per_page=PLANS_PER_PAGE,
    )
    plans = list(
        db.execute(
            select(ServicePlan)
            .order_by(ServicePlan.slug, ServicePlan.id)
            .offset(paginator.offset)
            .limit(paginator.limit)
        ).scalars()
    )
    rows = [
        {
            "plan": plan,
            "pieces_per_month": pieces_per_month_of(dict(plan.format_mix)),
            "platforms": platforms_of(dict(plan.format_mix)),
        }
        for plan in plans
    ]
    return templates.TemplateResponse(
        request=request,
        name="service_plans/list.html",
        context={
            "rows": rows,
            "paginator": paginator,
            "pager_base_url": "/service-plans",
        },
    )


@router.get("/service-plans/new", response_class=HTMLResponse)
def new_plan_form(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="service_plans/form.html",
        context={
            "mode": "create",
            "values": _form_values(),
            "valid_platforms": sorted(VALID_PLATFORMS),
            "valid_formats": sorted(VALID_FORMATS),
            "form_error": None,
            "field_errors": {},
        },
    )


@router.post("/service-plans", response_class=HTMLResponse)
def create_plan(
    request: Request,
    slug: str = Form(""),
    name: str = Form(""),
    format_mix_json: str = Form("{}"),
    includes_copy: str = Form(""),
    is_active: str = Form(""),
    db: Session = Depends(get_db),
) -> Response:
    values = _form_values(
        slug=slug,
        name=name,
        includes_copy=bool(includes_copy),
        is_active=bool(is_active),
    )
    values["format_mix_json"] = format_mix_json

    try:
        format_mix = _parse_format_mix(format_mix_json)
    except ValueError as exc:
        return _form_error_response(
            request, "create", values, str(exc), {"format_mix_json": str(exc)}, 422
        )

    try:
        payload = ServicePlanCreate(
            slug=slug,
            name=name,
            format_mix=format_mix,
            includes_copy=bool(includes_copy),
            is_active=bool(is_active),
        )
    except ValidationError as exc:
        return _form_error_response(
            request,
            "create",
            values,
            first_error_message(exc),
            field_errors(exc),
            422,
        )

    if service_plan_repo.get_by_slug(db, payload.slug) is not None:
        return _form_error_response(
            request,
            "create",
            values,
            f"Ya existe un plan con slug '{payload.slug}'.",
            {"slug": "ya en uso"},
            409,
        )

    created = service_plan_repo.create(db, payload)
    logger.info("service_plan_created_via_ui", slug=created.slug, plan_id=created.id)
    return RedirectResponse(url="/service-plans", status_code=303)


@router.get("/service-plans/{slug}/edit", response_class=HTMLResponse)
def edit_plan_form(
    slug: str, request: Request, db: Session = Depends(get_db)
) -> HTMLResponse:
    plan = service_plan_repo.get_by_slug(db, slug)
    if plan is None:
        raise HTTPException(status_code=404, detail=f"Plan '{slug}' no encontrado")
    return templates.TemplateResponse(
        request=request,
        name="service_plans/form.html",
        context={
            "mode": "edit",
            "current_plan": plan,
            "values": _form_values(
                slug=plan.slug,
                name=plan.name,
                format_mix=dict(plan.format_mix),
                includes_copy=plan.includes_copy,
                is_active=plan.is_active,
            ),
            "valid_platforms": sorted(VALID_PLATFORMS),
            "valid_formats": sorted(VALID_FORMATS),
            "form_error": None,
            "field_errors": {},
        },
    )


@router.post("/service-plans/{slug}/edit", response_class=HTMLResponse)
def edit_plan(
    slug: str,
    request: Request,
    name: str = Form(""),
    format_mix_json: str = Form("{}"),
    includes_copy: str = Form(""),
    is_active: str = Form(""),
    db: Session = Depends(get_db),
) -> Response:
    plan = service_plan_repo.get_by_slug(db, slug)
    if plan is None:
        raise HTTPException(status_code=404, detail=f"Plan '{slug}' no encontrado")

    values = _form_values(
        slug=plan.slug,
        name=name,
        includes_copy=bool(includes_copy),
        is_active=bool(is_active),
    )
    values["format_mix_json"] = format_mix_json

    try:
        format_mix = _parse_format_mix(format_mix_json)
    except ValueError as exc:
        return _form_error_response(
            request,
            "edit",
            values,
            str(exc),
            {"format_mix_json": str(exc)},
            422,
            current_plan=plan,
        )

    try:
        payload = ServicePlanUpdate(
            name=name,
            format_mix=format_mix,
            includes_copy=bool(includes_copy),
            is_active=bool(is_active),
        )
    except ValidationError as exc:
        return _form_error_response(
            request,
            "edit",
            values,
            first_error_message(exc),
            field_errors(exc),
            422,
            current_plan=plan,
        )

    service_plan_repo.update(
        db,
        plan,
        name=payload.name,
        format_mix=dict(payload.format_mix),
        includes_copy=payload.includes_copy,
        is_active=payload.is_active,
    )
    logger.info("service_plan_updated_via_ui", slug=plan.slug, plan_id=plan.id)
    return RedirectResponse(url="/service-plans", status_code=303)


def _form_error_response(
    request: Request,
    mode: str,
    values: dict[str, Any],
    form_error: str,
    field_errors: dict[str, str],
    status_code: int,
    *,
    current_plan: Any = None,
) -> Response:
    ctx: dict[str, Any] = {
        "mode": mode,
        "values": values,
        "valid_platforms": sorted(VALID_PLATFORMS),
        "valid_formats": sorted(VALID_FORMATS),
        "form_error": form_error,
        "field_errors": field_errors,
    }
    if current_plan is not None:
        ctx["current_plan"] = current_plan
    return templates.TemplateResponse(
        request=request,
        name="service_plans/form.html",
        context=ctx,
        status_code=status_code,
    )


