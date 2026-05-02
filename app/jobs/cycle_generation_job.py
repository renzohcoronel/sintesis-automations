"""Job quincenal de generación de grilla."""

from __future__ import annotations

from app.agents.content.strategy_coordinator import run_strategy_coordinator
from app.api.services.strategy_runner import create_agent_run_for_strategy
from app.core.logging import get_logger
from app.db.repositories import agent_run_repo, client_repo
from app.db.session import SessionLocal

logger = get_logger(__name__)


async def run_cycle_generation_job() -> None:
    db = SessionLocal()
    try:
        for client in client_repo.list_active(db):
            run = create_agent_run_for_strategy(
                db, client_id=client.id, client_slug=client.slug, weekly_trends=None
            )
            try:
                await run_strategy_coordinator(db, client.id, agent_run_id=run.id)
            except Exception as exc:  # noqa: BLE001
                logger.error(
                    "cycle_generation_job_failed",
                    client=client.slug,
                    error=str(exc),
                    agent_run_id=run.id,
                )
                # Defensa en profundidad: si el coordinator crasheó antes de
                # marcar el run como failed, lo hacemos acá.
                agent_run_repo.mark_failed(db, run.id, str(exc))
    finally:
        db.close()
