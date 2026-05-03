"""Endpoint manual JSON para disparar la generación de grilla quincenal."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.api.services.strategy_runner import (
    create_agent_run_for_strategy,
    run_workflow_for_run,
)
from app.core.exceptions import ClientNotFoundError
from app.db.repositories import client_repo

router = APIRouter(dependencies=[Depends(get_current_user)])


@router.post("/generate-cycle/{client_slug}")
async def trigger_generate_cycle(
    client_slug: str, db: Session = Depends(get_db)
) -> dict[str, object]:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))
    run = create_agent_run_for_strategy(
        db, client_id=client.id, client_slug=client.slug, weekly_trends=None
    )
    await run_workflow_for_run(
        agent_run_id=run.id,
        client_id=client.id,
        weekly_trends=None,
        commercial_dates=None,
        cycle_focus="",
        cycle_pillars=None,
    )
    return {"agent_run_id": run.id, "status": "triggered"}
