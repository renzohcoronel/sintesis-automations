"""Repositorio de AgentRun."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.db.models.agent_run import AgentRun


def create(
    db: Session,
    agent_name: str,
    input_hash: str,
    client_id: int | None = None,
    metadata: dict[str, Any] | None = None,
) -> AgentRun:
    run = AgentRun(
        agent_name=agent_name,
        client_id=client_id,
        status="running",
        input_hash=input_hash,
        metadata_json=metadata or {},
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def mark_finished(
    db: Session,
    run_id: int,
    output_hash: str | None = None,
    tokens_used: int | None = None,
    cost_usd: float | None = None,
) -> AgentRun | None:
    run = db.get(AgentRun, run_id)
    if run is None:
        return None
    run.status = "success"
    run.finished_at = datetime.utcnow()
    run.output_hash = output_hash
    run.tokens_used = tokens_used
    run.cost_usd = cost_usd
    db.commit()
    db.refresh(run)
    return run


def mark_failed(db: Session, run_id: int, error_message: str) -> AgentRun | None:
    run = db.get(AgentRun, run_id)
    if run is None:
        return None
    # Idempotente: el primer error es el más específico (suele venir del
    # workflow); no sobreescribir si ya está terminal.
    if run.status != "running":
        return run
    run.status = "failed"
    run.finished_at = datetime.utcnow()
    run.error_message = error_message
    db.commit()
    db.refresh(run)
    return run


def attach_cycle_id(db: Session, run_id: int, cycle_id: int) -> AgentRun | None:
    """Persiste el cycle_id que el `load_context` step creó dentro de metadata_json.

    Permite que el polling muestre piezas-persistidas-hasta-ahora de ese cycle
    sin tener que recurrir al heurístico 'último cycle del cliente'.
    """
    run = db.get(AgentRun, run_id)
    if run is None:
        return None
    metadata = dict(run.metadata_json or {})
    metadata["cycle_id"] = cycle_id
    run.metadata_json = metadata
    db.commit()
    db.refresh(run)
    return run


def set_agno_session_id(db: Session, run_id: int, session_id: str) -> AgentRun | None:
    """Persiste el session_id que el strategy_runner generó para Agno.

    Permite que la UI del chat-replay reconstruya el detalle del workflow run
    sin escanear `agno_sessions` por LIKE.
    """
    run = db.get(AgentRun, run_id)
    if run is None:
        return None
    metadata = dict(run.metadata_json or {})
    metadata["agno_session_id"] = session_id
    run.metadata_json = metadata
    db.commit()
    db.refresh(run)
    return run


def set_model_snapshot(
    db: Session, run_id: int, snapshot: dict[str, Any]
) -> AgentRun | None:
    """Persiste el snapshot resuelto al `load_context` step.

    Snapshot = `{"service_plan_slug": ..., "includes_copy": ..., "resolved_at": <iso ts>}`.
    Modelos por agente quedan en las tablas de Agno (AGNO_DATABASE_URL).
    """
    run = db.get(AgentRun, run_id)
    if run is None:
        return None
    metadata = dict(run.metadata_json or {})
    metadata["model_snapshot"] = snapshot
    run.metadata_json = metadata
    db.commit()
    db.refresh(run)
    return run
