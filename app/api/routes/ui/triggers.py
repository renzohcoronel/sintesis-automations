"""Trigger manual de la UI: dispara el Workflow Agno en background y expone
el endpoint de polling. Sin auth — el bind a 127.0.0.1 es la defensa."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Form,
    HTTPException,
    Request,
)
from fastapi.responses import HTMLResponse
from pydantic import ValidationError
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, templates
from app.api.services.strategy_runner import (
    create_agent_run_for_strategy,
    run_workflow_for_run,
)
from app.core.exceptions import ClientNotFoundError
from app.core.logging import get_logger
from app.db.models.agent_run import AgentRun
from app.db.models.content_cycle import ContentCycle
from app.db.models.content_piece import ContentPiece
from app.db.repositories import client_repo
from app.schemas.commercial_date import CommercialDate
from app.schemas.weekly_trend import WeeklyTrend

logger = get_logger(__name__)
router = APIRouter()

TIMEOUT_SECONDS = 600
RUNNING_CUTOFF_MINUTES = 30


def _parse_json_list(raw: str, field_name: str, schema: type[Any]) -> list[dict[str, Any]]:
    cleaned = (raw or "").strip()
    if not cleaned:
        return []
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=422, detail=f"{field_name}: JSON inválido ({exc.msg})"
        ) from exc
    if not isinstance(parsed, list):
        raise HTTPException(
            status_code=422,
            detail=f"{field_name}: debe ser una lista de objetos",
        )
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(parsed):
        if not isinstance(item, dict):
            raise HTTPException(
                status_code=422,
                detail=f"{field_name}[{idx}]: debe ser un objeto",
            )
        try:
            validated = schema.model_validate(item)
        except ValidationError as exc:
            errors = exc.errors()
            first = errors[0] if errors else {"msg": "shape inválida"}
            loc = ".".join(str(p) for p in first.get("loc", ()))
            raise HTTPException(
                status_code=422,
                detail=(
                    f"{field_name}[{idx}]: {loc}: "
                    f"{first.get('msg', 'shape inválida')}"
                ),
            ) from exc
        out.append(validated.model_dump(mode="json"))
    return out


def _parse_weekly_trends_json(raw: str) -> list[dict[str, Any]]:
    return _parse_json_list(raw, "weekly_trends_json", WeeklyTrend)


def _parse_commercial_dates_json(raw: str) -> list[dict[str, Any]]:
    return _parse_json_list(raw, "commercial_dates_json", CommercialDate)


def _has_active_run(db: Session, client_id: int) -> bool:
    cutoff = datetime.utcnow() - timedelta(minutes=RUNNING_CUTOFF_MINUTES)
    stmt = select(AgentRun).where(
        AgentRun.client_id == client_id,
        AgentRun.agent_name == "strategy_coordinator",
        AgentRun.status == "running",
        AgentRun.started_at > cutoff,
    )
    return db.execute(stmt).first() is not None


async def _run_workflow_in_background(
    *,
    run_id: int,
    client_id: int,
    weekly_trends: list[dict[str, Any]],
    commercial_dates: list[dict[str, Any]],
    cycle_focus: str,
    cycle_pillars: list[str],
) -> None:
    """BackgroundTask entry: el `mark_failed` defensivo ya lo hace el runner."""
    try:
        await run_workflow_for_run(
            agent_run_id=run_id,
            client_id=client_id,
            weekly_trends=weekly_trends,
            commercial_dates=commercial_dates,
            cycle_focus=cycle_focus,
            cycle_pillars=cycle_pillars,
        )
    except Exception as exc:  # noqa: BLE001
        logger.error(
            "background_workflow_failed",
            agent_run_id=run_id,
            client_id=client_id,
            error=str(exc),
        )


def _parse_cycle_pillars(raw: str) -> list[str]:
    """Acepta lista de pillars como CSV o JSON array. Cada item se trimea."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return []
    if cleaned.startswith("["):
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"cycle_pillars: JSON inválido ({exc.msg})",
            ) from exc
        if not isinstance(parsed, list):
            raise HTTPException(
                status_code=422,
                detail="cycle_pillars: debe ser una lista",
            )
        return [str(p).strip() for p in parsed if str(p).strip()]
    return [p.strip() for p in cleaned.split(",") if p.strip()]


@router.post("/clients/{client_slug}/generate", response_class=HTMLResponse)
def trigger_generate_ui(
    client_slug: str,
    request: Request,
    background_tasks: BackgroundTasks,
    weekly_trends_json: str = Form(""),
    commercial_dates_json: str = Form(""),
    cycle_focus: str = Form(""),
    cycle_pillars: str = Form(""),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))

    weekly_trends = _parse_weekly_trends_json(weekly_trends_json)
    commercial_dates = _parse_commercial_dates_json(commercial_dates_json)
    pillars = _parse_cycle_pillars(cycle_pillars)

    if _has_active_run(db, client.id):
        raise HTTPException(
            status_code=409,
            detail="Hay un run en curso para este cliente (≤30 min). Esperá o revisá los runs.",
        )

    run = create_agent_run_for_strategy(
        db,
        client_id=client.id,
        client_slug=client.slug,
        weekly_trends=weekly_trends,
    )
    background_tasks.add_task(
        _run_workflow_in_background,
        run_id=run.id,
        client_id=client.id,
        weekly_trends=weekly_trends,
        commercial_dates=commercial_dates,
        cycle_focus=cycle_focus.strip(),
        cycle_pillars=pillars,
    )
    logger.info(
        "ui_trigger_dispatched",
        agent_run_id=run.id,
        client_slug=client.slug,
        weekly_trends_count=len(weekly_trends),
        commercial_dates_count=len(commercial_dates),
        cycle_focus_present=bool(cycle_focus.strip()),
        cycle_pillars_count=len(pillars),
    )

    return templates.TemplateResponse(
        request=request,
        name="runs/_polling.html",
        context={
            "run_id": run.id,
            "client_slug": client.slug,
            "state": {"status": "running", "elapsed_seconds": 0, "pieces_generated": 0},
        },
    )


@router.post("/triggers/generate-all", response_class=HTMLResponse)
def trigger_generate_all_ui(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Dispara la generación de grilla para TODOS los clientes activos.

    Reemplaza al cron `biweekly_cycle_generation` removido — la operación
    ahora la dispara el operador con el botón del dashboard. Por cada
    cliente activo crea su propio `AgentRun` y lo encola como BackgroundTask
    independiente. Si un cliente ya tiene un run en curso (≤30 min), se
    saltea — no se cancela ni reemplaza.
    """
    dispatched: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for client in client_repo.list_active(db):
        if _has_active_run(db, client.id):
            skipped.append({"slug": client.slug, "name": client.name})
            continue
        run = create_agent_run_for_strategy(
            db,
            client_id=client.id,
            client_slug=client.slug,
            weekly_trends=None,
        )
        background_tasks.add_task(
            _run_workflow_in_background,
            run_id=run.id,
            client_id=client.id,
            weekly_trends=[],
            commercial_dates=[],
            cycle_focus="",
            cycle_pillars=[],
        )
        dispatched.append({"slug": client.slug, "name": client.name, "run_id": run.id})
        logger.info(
            "ui_trigger_all_dispatched",
            agent_run_id=run.id,
            client_slug=client.slug,
        )

    return templates.TemplateResponse(
        request=request,
        name="_components/generate_all_result.html",
        context={"dispatched": dispatched, "skipped": skipped},
    )


@router.get("/api/runs/{run_id}/status", response_class=HTMLResponse)
def run_status(
    run_id: int,
    request: Request,
    slug: str | None = None,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    run = db.get(AgentRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} no encontrado")
    if slug is not None:
        client = client_repo.get_by_id(db, run.client_id) if run.client_id else None
        if client is None or client.slug != slug:
            raise HTTPException(status_code=404, detail=f"Run {run_id} no encontrado")
        client_slug = client.slug
    else:
        client = client_repo.get_by_id(db, run.client_id) if run.client_id else None
        client_slug = client.slug if client else ""

    elapsed = int((datetime.utcnow() - run.started_at).total_seconds())

    cycle_id: int | None = None
    if run.metadata_json:
        cycle_id = run.metadata_json.get("cycle_id")
    if cycle_id is None and run.status == "success" and run.client_id is not None:
        last_cycle_stmt = (
            select(ContentCycle)
            .where(ContentCycle.client_id == run.client_id)
            .order_by(desc(ContentCycle.id))
            .limit(1)
        )
        cycle_row = db.execute(last_cycle_stmt).scalar_one_or_none()
        cycle_id = cycle_row.id if cycle_row else None

    pieces_generated = 0
    if cycle_id is not None:
        pieces_generated = int(
            db.execute(
                select(func.count(ContentPiece.id)).where(
                    ContentPiece.cycle_id == cycle_id
                )
            ).scalar_one()
        )

    state_status = (
        "stuck"
        if run.status == "running" and elapsed > TIMEOUT_SECONDS
        else run.status
    )

    state: dict[str, Any] = {
        "status": state_status,
        "elapsed_seconds": elapsed,
        "tokens_used": run.tokens_used,
        "cost_usd": run.cost_usd,
        "cycle_id": cycle_id,
        "pieces_generated": pieces_generated,
        "error_message": run.error_message,
    }
    return templates.TemplateResponse(
        request=request,
        name="runs/_polling.html",
        context={
            "run_id": run.id,
            "client_slug": client_slug,
            "state": state,
        },
    )
