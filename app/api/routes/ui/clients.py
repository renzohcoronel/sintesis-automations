"""UI de clientes: lista global + CRUD (crear, editar, activar/desactivar) + detalle."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, templates
from app.core.exceptions import ClientNotFoundError
from app.core.logging import get_logger
from app.db.models.agent_run import AgentRun
from app.db.models.content_cycle import ContentCycle
from app.db.models.content_piece import ContentPiece
from app.db.repositories import client_repo
from app.schemas.client import ALLOWED_PLATFORMS, ClientCreate, ClientUpdate

logger = get_logger(__name__)
router = APIRouter()


def _parse_pillars(raw: str) -> dict[str, float]:
    raw = raw.strip()
    if not raw:
        return {}
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON de pillars inválido: {exc.msg}") from exc
    if not isinstance(loaded, dict):
        raise ValueError("pillars debe ser un objeto JSON {nombre: peso}")
    out: dict[str, float] = {}
    for name, weight in loaded.items():
        if not isinstance(name, str) or not isinstance(weight, (int, float)):
            raise ValueError("pillars debe mapear str → number")
        out[name] = float(weight)
    return out


def _form_values(
    *,
    slug: str = "",
    name: str = "",
    notion_page_id: str = "",
    is_active: bool = True,
    active_platforms: list[str] | None = None,
    pillars: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "slug": slug,
        "name": name,
        "notion_page_id": notion_page_id,
        "is_active": is_active,
        "active_platforms": active_platforms or [],
        "pillars_json": json.dumps(pillars or {}, indent=2, sort_keys=True),
    }


def _checkbox_to_list(raw: list[str]) -> list[str]:
    return [v for v in raw if v]


# IMPORTANT: routes are matched in declaration order. Static segments like
# `/clients/new` must precede the parameterised `/clients/{client_slug}`.


@router.get("/clients", response_class=HTMLResponse)
def list_clients(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    rows = []
    for client in client_repo.list_all(db):
        cycles_count = db.execute(
            select(func.count(ContentCycle.id)).where(ContentCycle.client_id == client.id)
        ).scalar_one()
        rows.append({"client": client, "cycles_count": int(cycles_count)})
    return templates.TemplateResponse(
        request=request,
        name="clients/list.html",
        context={"rows": rows, "allowed_platforms": sorted(ALLOWED_PLATFORMS)},
    )


@router.get("/clients/new", response_class=HTMLResponse)
def new_client_form(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="clients/form.html",
        context={
            "mode": "create",
            "allowed_platforms": sorted(ALLOWED_PLATFORMS),
            "values": _form_values(),
            "form_error": None,
            "field_errors": {},
        },
    )


@router.post("/clients", response_class=HTMLResponse)
def create_client(
    request: Request,
    slug: str = Form(""),
    name: str = Form(""),
    notion_page_id: str = Form(""),
    is_active: str = Form(""),
    active_platforms: list[str] = Form(default_factory=list),
    pillars_json: str = Form("{}"),
    db: Session = Depends(get_db),
) -> Response:
    platforms = _checkbox_to_list(active_platforms)
    values = _form_values(
        slug=slug,
        name=name,
        notion_page_id=notion_page_id,
        is_active=bool(is_active),
        active_platforms=platforms,
    )
    values["pillars_json"] = pillars_json

    try:
        pillars = _parse_pillars(pillars_json)
    except ValueError as exc:
        return templates.TemplateResponse(
            request=request,
            name="clients/form.html",
            context={
                "mode": "create",
                "allowed_platforms": sorted(ALLOWED_PLATFORMS),
                "values": values,
                "form_error": str(exc),
                "field_errors": {"pillars_json": str(exc)},
            },
            status_code=422,
        )

    try:
        payload = ClientCreate(
            slug=slug,
            name=name,
            notion_page_id=notion_page_id,
            is_active=bool(is_active),
            active_platforms=platforms,
            pillars=pillars,
        )
    except ValidationError as exc:
        return templates.TemplateResponse(
            request=request,
            name="clients/form.html",
            context={
                "mode": "create",
                "allowed_platforms": sorted(ALLOWED_PLATFORMS),
                "values": values,
                "form_error": _first_error_message(exc),
                "field_errors": _field_errors(exc),
            },
            status_code=422,
        )

    if client_repo.get_by_slug(db, payload.slug) is not None:
        return templates.TemplateResponse(
            request=request,
            name="clients/form.html",
            context={
                "mode": "create",
                "allowed_platforms": sorted(ALLOWED_PLATFORMS),
                "values": values,
                "form_error": f"Ya existe un cliente con slug '{payload.slug}'.",
                "field_errors": {"slug": "ya en uso"},
            },
            status_code=409,
        )

    created = client_repo.create(db, payload)
    logger.info("client_created_via_ui", slug=created.slug, client_id=created.id)
    return RedirectResponse(url=f"/clients/{created.slug}", status_code=303)


@router.get("/clients/{client_slug}/edit", response_class=HTMLResponse)
def edit_client_form(
    client_slug: str, request: Request, db: Session = Depends(get_db)
) -> HTMLResponse:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))
    return templates.TemplateResponse(
        request=request,
        name="clients/form.html",
        context={
            "mode": "edit",
            "current_client": client,
            "allowed_platforms": sorted(ALLOWED_PLATFORMS),
            "values": _form_values(
                slug=client.slug,
                name=client.name,
                notion_page_id=client.notion_page_id,
                is_active=client.is_active,
                active_platforms=list(client.active_platforms),
                pillars=dict(client.pillars),
            ),
            "form_error": None,
            "field_errors": {},
        },
    )


@router.post("/clients/{client_slug}/edit", response_class=HTMLResponse)
def edit_client(
    client_slug: str,
    request: Request,
    name: str = Form(""),
    notion_page_id: str = Form(""),
    active_platforms: list[str] = Form(default_factory=list),
    pillars_json: str = Form("{}"),
    db: Session = Depends(get_db),
) -> Response:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))

    platforms = _checkbox_to_list(active_platforms)
    values = _form_values(
        slug=client.slug,
        name=name,
        notion_page_id=notion_page_id,
        is_active=client.is_active,
        active_platforms=platforms,
    )
    values["pillars_json"] = pillars_json

    try:
        pillars = _parse_pillars(pillars_json)
    except ValueError as exc:
        return templates.TemplateResponse(
            request=request,
            name="clients/form.html",
            context={
                "mode": "edit",
                "current_client": client,
                "allowed_platforms": sorted(ALLOWED_PLATFORMS),
                "values": values,
                "form_error": str(exc),
                "field_errors": {"pillars_json": str(exc)},
            },
            status_code=422,
        )

    try:
        payload = ClientUpdate(
            name=name,
            notion_page_id=notion_page_id,
            active_platforms=platforms,
            pillars=pillars,
        )
    except ValidationError as exc:
        return templates.TemplateResponse(
            request=request,
            name="clients/form.html",
            context={
                "mode": "edit",
                "current_client": client,
                "allowed_platforms": sorted(ALLOWED_PLATFORMS),
                "values": values,
                "form_error": _first_error_message(exc),
                "field_errors": _field_errors(exc),
            },
            status_code=422,
        )

    client_repo.update(
        db,
        client,
        name=payload.name,
        notion_page_id=payload.notion_page_id,
        active_platforms=list(payload.active_platforms),
        pillars=dict(payload.pillars),
    )
    logger.info("client_updated_via_ui", slug=client.slug, client_id=client.id)
    return RedirectResponse(url=f"/clients/{client.slug}", status_code=303)


@router.post("/clients/{client_slug}/toggle-active", response_class=HTMLResponse)
def toggle_active(
    client_slug: str, db: Session = Depends(get_db)
) -> Response:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))
    new_state = not client.is_active
    client_repo.set_active(db, client, is_active=new_state)
    logger.info(
        "client_toggle_active",
        slug=client.slug,
        is_active=new_state,
    )
    return RedirectResponse(url="/clients", status_code=303)


@router.get("/clients/{client_slug}", response_class=HTMLResponse)
def client_detail(
    client_slug: str, request: Request, db: Session = Depends(get_db)
) -> HTMLResponse:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))

    cycles_stmt = (
        select(ContentCycle)
        .where(ContentCycle.client_id == client.id)
        .order_by(desc(ContentCycle.generated_at))
    )
    cycles = list(db.execute(cycles_stmt).scalars())

    rows = []
    for cycle in cycles:
        total = db.execute(
            select(func.count(ContentPiece.id)).where(ContentPiece.cycle_id == cycle.id)
        ).scalar_one()
        manual = db.execute(
            select(func.count(ContentPiece.id)).where(
                ContentPiece.cycle_id == cycle.id,
                ContentPiece.status == "requiere_revision_manual",
            )
        ).scalar_one()
        rows.append({"cycle": cycle, "total": int(total), "manual_review": int(manual)})

    last_run_stmt = (
        select(AgentRun)
        .where(
            AgentRun.client_id == client.id,
            AgentRun.agent_name == "strategy_coordinator",
        )
        .order_by(desc(AgentRun.started_at))
        .limit(1)
    )
    last_run = db.execute(last_run_stmt).scalar_one_or_none()

    return templates.TemplateResponse(
        request=request,
        name="clients/detail.html",
        context={"current_client": client, "rows": rows, "last_run": last_run},
    )


def _first_error_message(exc: ValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "validación falló"
    first = errors[0]
    loc = ".".join(str(p) for p in first.get("loc", ()))
    msg = first.get("msg", "valor inválido")
    return f"{loc}: {msg}" if loc else msg


def _field_errors(exc: ValidationError) -> dict[str, str]:
    out: dict[str, str] = {}
    for err in exc.errors():
        loc = ".".join(str(p) for p in err.get("loc", ()))
        if loc:
            out[loc] = err.get("msg", "valor inválido")
    return out
