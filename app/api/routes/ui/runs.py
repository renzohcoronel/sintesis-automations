"""Timeline de mensajes input/output entre agentes para un run específico."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.api.deps import get_db, templates
from app.db.models.agent_run import AgentRun
from app.db.repositories import agent_message_repo, client_repo

router = APIRouter()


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
