"""Listado de runs por cliente.

El detalle granular del workflow (steps, mensajes por agente, métricas por
step) se persiste en las tablas nativas de Agno (`SqliteDb`). Esta vista
muestra solo el handle del run (`agent_run`).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, templates
from app.api.services.run_chat import build_chat_timeline
from app.core.exceptions import ClientNotFoundError
from app.db.models.agent_run import AgentRun
from app.db.models.client import Client
from app.db.repositories import client_repo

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


@router.get("/runs/{run_id}/chat", response_class=HTMLResponse)
def run_chat(
    run_id: int, request: Request, db: Session = Depends(get_db)
) -> HTMLResponse:
    """Chat-replay del workflow run: agentes y executors como una conversación."""
    run = db.get(AgentRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} no encontrado")
    client = db.get(Client, run.client_id) if run.client_id is not None else None
    timeline = build_chat_timeline(db, run)
    return templates.TemplateResponse(
        request=request,
        name="runs/chat.html",
        context={
            "current_client": client,
            "run": run,
            "timeline": timeline,
        },
    )
