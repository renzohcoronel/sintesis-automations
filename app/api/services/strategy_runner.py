"""Helper compartido entre el cron y los triggers HTTP para crear el AgentRun
del strategy_coordinator antes de invocar el coordinator."""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.db.models.agent_run import AgentRun
from app.db.repositories import agent_run_repo


def _hash(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def create_agent_run_for_strategy(
    db: Session,
    *,
    client_id: int,
    client_slug: str,
    weekly_trends: list[dict[str, Any]] | None = None,
) -> AgentRun:
    """Crea un AgentRun row con status='running' antes de despachar el coordinator.

    El input_hash incluye los weekly_trends para que dos requests con distinto
    payload generen runs auditables como distintos. cycle_id se agrega después,
    en metadata, una vez que el coordinator crea el cycle.
    """
    today = date.today()
    cycle_start = today
    cycle_end = today + timedelta(days=14)
    input_payload = {
        "client_slug": client_slug,
        "cycle_start": cycle_start.isoformat(),
        "cycle_end": cycle_end.isoformat(),
        "weekly_trends": weekly_trends or [],
    }
    return agent_run_repo.create(
        db,
        agent_name="strategy_coordinator",
        input_hash=_hash(input_payload),
        client_id=client_id,
    )
