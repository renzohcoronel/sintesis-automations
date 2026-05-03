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
from app.core.exceptions import ClientNotFoundError
from app.db.models.agent_run import AgentRun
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
