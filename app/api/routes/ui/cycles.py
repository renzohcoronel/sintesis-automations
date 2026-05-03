"""Vista de cycle: tabla de piezas con su status y violations."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, templates
from app.core.exceptions import ClientNotFoundError
from app.db.models.agent_run import AgentRun
from app.db.models.content_cycle import ContentCycle
from app.db.repositories import client_repo, content_piece_repo

router = APIRouter()


@router.get(
    "/clients/{client_slug}/cycles/{cycle_id}", response_class=HTMLResponse
)
def cycle_detail(
    client_slug: str,
    cycle_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))
    cycle = db.get(ContentCycle, cycle_id)
    if cycle is None or cycle.client_id != client.id:
        raise HTTPException(status_code=404, detail=f"Cycle {cycle_id} no encontrado")

    pieces = content_piece_repo.get_by_cycle(db, cycle_id)

    runs_stmt = (
        select(AgentRun)
        .where(
            AgentRun.client_id == client.id,
            AgentRun.agent_name == "strategy_coordinator",
        )
        .order_by(desc(AgentRun.started_at))
        .limit(5)
    )
    recent_runs = list(db.execute(runs_stmt).scalars())

    # Buscar el run que generó este cycle por metadata_json.cycle_id.
    cycle_run: AgentRun | None = None
    for run in recent_runs:
        if run.metadata_json and run.metadata_json.get("cycle_id") == cycle_id:
            cycle_run = run
            break

    return templates.TemplateResponse(
        request=request,
        name="cycles/detail.html",
        context={
            "current_client": client,
            "cycle": cycle,
            "pieces": pieces,
            "recent_runs": recent_runs,
            "cycle_run": cycle_run,
        },
    )
