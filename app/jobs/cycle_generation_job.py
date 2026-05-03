"""Job quincenal de generación de grilla: invoca el Workflow Agno por cliente activo."""

from __future__ import annotations

import contextlib

from app.api.services.strategy_runner import (
    create_agent_run_for_strategy,
    run_workflow_for_run,
)
from app.core.logging import get_logger
from app.db.repositories import agent_run_repo, client_repo
from app.db.session import SessionLocal

logger = get_logger(__name__)


async def run_cycle_generation_job() -> None:
    # Listamos clientes con una sesión efímera (la cerramos antes de iterar
    # para no compartir sesión entre clientes — un fallo en cliente N dejaría
    # la sesión en `needs-rollback` y los clientes N+1, N+2, ... fallarían).
    list_db = SessionLocal()
    try:
        active_clients = [
            (c.id, c.slug) for c in client_repo.list_active(list_db)
        ]
    finally:
        list_db.close()

    for client_id, client_slug in active_clients:
        db = SessionLocal()
        try:
            run = create_agent_run_for_strategy(
                db,
                client_id=client_id,
                client_slug=client_slug,
                weekly_trends=None,
            )
        finally:
            db.close()

        try:
            await run_workflow_for_run(
                agent_run_id=run.id,
                client_id=client_id,
                weekly_trends=None,
                commercial_dates=None,
                cycle_focus="",
                cycle_pillars=None,
            )
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "cycle_generation_job_failed",
                client=client_slug,
                error=str(exc),
                agent_run_id=run.id,
            )
            db_err = SessionLocal()
            try:
                with contextlib.suppress(Exception):
                    db_err.rollback()
                agent_run_repo.mark_failed(db_err, run.id, str(exc))
            finally:
                db_err.close()
