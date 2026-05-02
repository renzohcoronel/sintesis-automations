"""Timeline de un run + listado completo de runs por cliente (F2.R8)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, templates
from app.core.exceptions import ClientNotFoundError
from app.db.models.agent_run import AgentRun
from app.db.repositories import agent_message_repo, client_repo

router = APIRouter()


@router.get("/clients/{client_slug}/runs", response_class=HTMLResponse)
def list_runs(
    client_slug: str, request: Request, db: Session = Depends(get_db)
) -> HTMLResponse:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))

    stmt = (
        select(AgentRun)
        .where(AgentRun.client_id == client.id)
        .order_by(desc(AgentRun.started_at))
    )
    runs = list(db.execute(stmt).scalars())
    return templates.TemplateResponse(
        request=request,
        name="runs/list.html",
        context={"current_client": client, "runs": runs},
    )


@router.get("/runs/{run_id}/timeline", response_class=HTMLResponse)
def run_timeline(
    run_id: int, request: Request, db: Session = Depends(get_db)
) -> HTMLResponse:
    run = db.get(AgentRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} no encontrado")
    client = client_repo.get_by_id(db, run.client_id) if run.client_id else None
    messages = agent_message_repo.list_by_run_id(db, run_id)
    return templates.TemplateResponse(
        request=request,
        name="runs/timeline.html",
        context={
            "current_client": client,
            "run": run,
            "messages": messages,
        },
    )
