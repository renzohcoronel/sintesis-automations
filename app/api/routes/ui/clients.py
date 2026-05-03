"""UI de clientes: lista global + CRUD (crear, editar, activar/desactivar) + detalle."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.api.deps import (
    field_errors,
    first_error_message,
    get_current_user,
    get_db,
    templates,
)
from app.api.services.pagination import Paginator
from app.core.exceptions import ClientNotFoundError
from app.core.logging import get_logger
from app.db.models.agent_run import AgentRun
from app.db.models.client import Client
from app.db.models.content_cycle import ContentCycle
from app.db.models.content_piece import ContentPiece
from app.db.repositories import client_repo, service_plan_repo
from app.schemas.client import ClientCreate, ClientUpdate

logger = get_logger(__name__)
router = APIRouter(dependencies=[Depends(get_current_user)])

# per_page por defecto. Clientes no crece rápido pero el N+1 (subquery por
# cliente para cycles_count) se beneficia de tope explícito.
CLIENTS_PER_PAGE = 20
# Cycles por cliente: 2/mes lineal — 12 = 6 meses por página, alineado al ciclo
# operativo del equipo.
CYCLES_PER_PAGE = 12


def _form_values(
    *,
    slug: str = "",
    name: str = "",
    notion_page_id: str = "",
    is_active: bool = True,
    service_plan_id: int | None = None,
) -> dict[str, Any]:
    return {
        "slug": slug,
        "name": name,
        "notion_page_id": notion_page_id,
        "is_active": is_active,
        "service_plan_id": service_plan_id,
    }


def _coerce_plan_id(raw: str) -> int | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


# IMPORTANT: routes are matched in declaration order. Static segments like
# `/clients/new` must precede the parameterised `/clients/{client_slug}`.


@router.get("/clients", response_class=HTMLResponse)
def list_clients(
    request: Request,
    page: int | None = Query(None, ge=1),
    per_page: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    total = db.execute(select(func.count(Client.id))).scalar_one()
    paginator = Paginator.build(
        page=page, per_page=per_page, total=int(total),
        default_per_page=CLIENTS_PER_PAGE,
    )

    page_clients = list(
        db.execute(
            select(Client)
            .order_by(Client.slug, Client.id)
            .offset(paginator.offset)
            .limit(paginator.limit)
        ).scalars()
    )

    # Subquery cycles_count solo sobre la página visible (no sobre todos).
    rows = []
    for client in page_clients:
        cycles_count = db.execute(
            select(func.count(ContentCycle.id)).where(ContentCycle.client_id == client.id)
        ).scalar_one()
        rows.append({"client": client, "cycles_count": int(cycles_count)})

    return templates.TemplateResponse(
        request=request,
        name="clients/list.html",
        context={
            "rows": rows,
            "paginator": paginator,
            "pager_base_url": "/clients",
        },
    )


@router.get("/clients/new", response_class=HTMLResponse)
def new_client_form(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    plans = service_plan_repo.list_active(db)
    return templates.TemplateResponse(
        request=request,
        name="clients/form.html",
        context={
            "mode": "create",
            "values": _form_values(),
            "plans": plans,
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
    service_plan_id: str = Form(""),
    db: Session = Depends(get_db),
) -> Response:
    plan_id = _coerce_plan_id(service_plan_id)
    values = _form_values(
        slug=slug,
        name=name,
        notion_page_id=notion_page_id,
        is_active=bool(is_active),
        service_plan_id=plan_id,
    )

    if plan_id is None or service_plan_repo.get_by_id(db, plan_id) is None:
        return _form_error_response(
            request,
            "create",
            db,
            values,
            "Seleccioná un plan válido.",
            {"service_plan_id": "plan inválido"},
            422,
        )

    try:
        payload = ClientCreate(
            slug=slug,
            name=name,
            notion_page_id=notion_page_id,
            is_active=bool(is_active),
            service_plan_id=plan_id,
        )
    except ValidationError as exc:
        return _form_error_response(
            request,
            "create",
            db,
            values,
            first_error_message(exc),
            field_errors(exc),
            422,
        )

    if client_repo.get_by_slug(db, payload.slug) is not None:
        return _form_error_response(
            request,
            "create",
            db,
            values,
            f"Ya existe un cliente con slug '{payload.slug}'.",
            {"slug": "ya en uso"},
            409,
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
    plans = service_plan_repo.list_active(db)
    # Asegurar que el plan actual aparece aunque esté inactivo (para editarlo).
    if client.service_plan and client.service_plan not in plans:
        plans = [client.service_plan, *plans]
    return templates.TemplateResponse(
        request=request,
        name="clients/form.html",
        context={
            "mode": "edit",
            "current_client": client,
            "plans": plans,
            "values": _form_values(
                slug=client.slug,
                name=client.name,
                notion_page_id=client.notion_page_id,
                is_active=client.is_active,
                service_plan_id=client.service_plan_id,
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
    service_plan_id: str = Form(""),
    db: Session = Depends(get_db),
) -> Response:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))

    plan_id = _coerce_plan_id(service_plan_id)
    values = _form_values(
        slug=client.slug,
        name=name,
        notion_page_id=notion_page_id,
        is_active=client.is_active,
        service_plan_id=plan_id,
    )

    if plan_id is None or service_plan_repo.get_by_id(db, plan_id) is None:
        return _form_error_response(
            request,
            "edit",
            db,
            values,
            "Seleccioná un plan válido.",
            {"service_plan_id": "plan inválido"},
            422,
            current_client=client,
        )

    try:
        payload = ClientUpdate(
            name=name,
            notion_page_id=notion_page_id,
            service_plan_id=plan_id,
        )
    except ValidationError as exc:
        return _form_error_response(
            request,
            "edit",
            db,
            values,
            first_error_message(exc),
            field_errors(exc),
            422,
            current_client=client,
        )

    client_repo.update(
        db,
        client,
        name=payload.name,
        notion_page_id=payload.notion_page_id,
        service_plan_id=payload.service_plan_id,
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
    client_slug: str,
    request: Request,
    page: int | None = Query(None, ge=1),
    per_page: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))

    cycles_total = db.execute(
        select(func.count(ContentCycle.id)).where(ContentCycle.client_id == client.id)
    ).scalar_one()
    paginator = Paginator.build(
        page=page, per_page=per_page, total=int(cycles_total),
        default_per_page=CYCLES_PER_PAGE,
    )

    cycles_stmt = (
        select(ContentCycle)
        .where(ContentCycle.client_id == client.id)
        .order_by(desc(ContentCycle.generated_at), desc(ContentCycle.id))
        .offset(paginator.offset)
        .limit(paginator.limit)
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
        context={
            "current_client": client,
            "rows": rows,
            "last_run": last_run,
            "paginator": paginator,
            "pager_base_url": f"/clients/{client.slug}",
        },
    )


def _form_error_response(
    request: Request,
    mode: str,
    db: Session,
    values: dict[str, Any],
    form_error: str,
    field_errors: dict[str, str],
    status_code: int,
    *,
    current_client: Any = None,
) -> Response:
    plans = service_plan_repo.list_active(db)
    if current_client is not None and current_client.service_plan not in plans:
        plans = [current_client.service_plan, *plans]
    ctx: dict[str, Any] = {
        "mode": mode,
        "values": values,
        "plans": plans,
        "form_error": form_error,
        "field_errors": field_errors,
    }
    if current_client is not None:
        ctx["current_client"] = current_client
    return templates.TemplateResponse(
        request=request,
        name="clients/form.html",
        context=ctx,
        status_code=status_code,
    )


