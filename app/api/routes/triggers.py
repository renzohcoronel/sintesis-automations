"""Endpoints manuales para disparar la generación de grilla quincenal."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.agents.content.strategy_coordinator import run_strategy_coordinator
from app.api.deps import get_db
from app.api.services.strategy_runner import create_agent_run_for_strategy
from app.core.exceptions import ClientNotFoundError
from app.db.repositories import client_repo

router = APIRouter()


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
    output = await run_strategy_coordinator(db, client.id, agent_run_id=run.id)
    return output.model_dump(mode="json")
