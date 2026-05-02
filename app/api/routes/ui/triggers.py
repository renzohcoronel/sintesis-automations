"""Trigger manual de la UI: dispara la generación de cycle en background y
expone el endpoint de polling. Sin auth — el bind a 127.0.0.1 es la defensa."""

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
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.agents.content.strategy_coordinator import run_strategy_coordinator
from app.api.deps import get_db, templates
from app.api.services.strategy_runner import create_agent_run_for_strategy
from app.core.exceptions import ClientNotFoundError
from app.core.logging import get_logger
from app.db.models.agent_run import AgentRun
from app.db.models.content_cycle import ContentCycle
from app.db.repositories import agent_run_repo, client_repo
from app.db.session import SessionLocal
from app.schemas.weekly_trend import WeeklyTrend

logger = get_logger(__name__)
router = APIRouter()

TIMEOUT_SECONDS = 600
RUNNING_CUTOFF_MINUTES = 30


def _parse_weekly_trends_json(raw: str) -> list[dict[str, Any]]:
    """Devuelve lista de dicts validados o lanza HTTPException 422."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return []
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=422, detail=f"weekly_trends_json: JSON inválido ({exc.msg})"
        ) from exc
    if not isinstance(parsed, list):
        raise HTTPException(
            status_code=422,
            detail="weekly_trends_json: debe ser una lista de objetos",
        )
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(parsed):
        if not isinstance(item, dict):
            raise HTTPException(
                status_code=422,
                detail=f"weekly_trends_json[{idx}]: debe ser un objeto",
            )
        try:
            trend = WeeklyTrend.model_validate(item)
        except ValidationError as exc:
            errors = exc.errors()
            first = errors[0] if errors else {"msg": "shape inválida"}
            loc = ".".join(str(p) for p in first.get("loc", ()))
            raise HTTPException(
                status_code=422,
                detail=(
                    f"weekly_trends_json[{idx}]: {loc}: "
                    f"{first.get('msg', 'shape inválida')}"
                ),
            ) from exc
        out.append(trend.model_dump(mode="json"))
    return out


def _has_active_run(db: Session, client_id: int) -> bool:
    cutoff = datetime.utcnow() - timedelta(minutes=RUNNING_CUTOFF_MINUTES)
    stmt = select(AgentRun).where(
        AgentRun.client_id == client_id,
        AgentRun.agent_name == "strategy_coordinator",
        AgentRun.status == "running",
        AgentRun.started_at > cutoff,
    )
    return db.execute(stmt).first() is not None


async def _run_strategy_in_background(
    *, run_id: int, client_id: int, weekly_trends: list[dict[str, Any]]
) -> None:
    """Background entry point. Abre su propia sesión y la cierra en finally."""
    db_bg = SessionLocal()
    try:
        await run_strategy_coordinator(
            db_bg,
            client_id,
            agent_run_id=run_id,
            weekly_trends=weekly_trends,
        )
    except Exception as exc:  # noqa: BLE001
        logger.error(
            "background_run_failed",
            agent_run_id=run_id,
            client_id=client_id,
            error=str(exc),
        )
        # Defensa en profundidad: si el coordinator no marcó el run como
        # failed (raise antes de su except), lo hacemos acá.
        agent_run_repo.mark_failed(db_bg, run_id, str(exc))
    finally:
        db_bg.close()


@router.post("/clients/{client_slug}/generate", response_class=HTMLResponse)
def trigger_generate_ui(
    client_slug: str,
    request: Request,
    background_tasks: BackgroundTasks,
    weekly_trends_json: str = Form(""),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))

    weekly_trends = _parse_weekly_trends_json(weekly_trends_json)

    if _has_active_run(db, client.id):
        raise HTTPException(
            status_code=409,
            detail="Hay un run en curso para este cliente (≤30 min). Esperá o revisá el timeline.",
        )

    run = create_agent_run_for_strategy(
        db,
        client_id=client.id,
        client_slug=client.slug,
        weekly_trends=weekly_trends,
    )
    background_tasks.add_task(
        _run_strategy_in_background,
        run_id=run.id,
        client_id=client.id,
        weekly_trends=weekly_trends,
    )
    logger.info(
        "ui_trigger_dispatched",
        agent_run_id=run.id,
        client_slug=client.slug,
        weekly_trends_count=len(weekly_trends),
    )

    return templates.TemplateResponse(
        request=request,
        name="runs/_polling.html",
        context={
            "run_id": run.id,
            "client_slug": client.slug,
            "state": {"status": "running", "elapsed_seconds": 0},
        },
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
    # Defense-in-depth IDOR: si el caller pasa slug, validar que matchea
    # el cliente del run. La UI siempre lo pasa.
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
    if run.status == "success" and run.client_id is not None:
        last_cycle_stmt = (
            select(ContentCycle)
            .where(ContentCycle.client_id == run.client_id)
            .order_by(desc(ContentCycle.id))
            .limit(1)
        )
        cycle_row = db.execute(last_cycle_stmt).scalar_one_or_none()
        cycle_id = cycle_row.id if cycle_row else None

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
