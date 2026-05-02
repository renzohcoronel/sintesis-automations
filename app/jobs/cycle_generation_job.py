"""Job quincenal de generación de grilla."""

from __future__ import annotations

from app.agents.content.strategy_coordinator import run_strategy_coordinator
from app.core.logging import get_logger
from app.db.repositories import client_repo
from app.db.session import SessionLocal

logger = get_logger(__name__)


async def run_cycle_generation_job() -> None:
    db = SessionLocal()
    try:
        for client in client_repo.list_active(db):
            try:
                await run_strategy_coordinator(db, client.id)
            except Exception as exc:  # noqa: BLE001
                logger.error(
                    "cycle_generation_job_failed", client=client.slug, error=str(exc)
                )
    finally:
        db.close()
