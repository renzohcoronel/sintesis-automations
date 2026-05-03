"""Helper compartido entre cron + triggers HTTP/UI:

- Crea el `agent_run` row sincrónicamente (la UI lo necesita para el primer poll).
- Invoca el Workflow Agno en background y mapea su `WorkflowRunOutput` al row.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.models.agent_run import AgentRun
from app.db.repositories import agent_run_repo
from app.db.session import SessionLocal
from app.workflows.content_workflow import WORKFLOW_NAME, build_content_workflow

logger = get_logger(__name__)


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
    """Crea un `AgentRun` con `status='running'`. Devuelve el row para que el
    caller agarre `run.id` y lance el background task.

    El `agent_name` se mantiene `strategy_coordinator` para no romper queries
    existentes que lo filtran por nombre — cambiarlo es trabajo de UI nueva.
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


async def run_workflow_for_run(
    *,
    agent_run_id: int,
    client_id: int,
    weekly_trends: list[dict[str, Any]] | None = None,
    commercial_dates: list[dict[str, Any]] | None = None,
    cycle_focus: str = "",
    cycle_pillars: list[str] | None = None,
) -> None:
    """Invoca el Workflow Agno y persiste el resultado en el `agent_run` row.

    Pensado para ser llamado desde un BackgroundTask o desde el cron — abre
    su propia `SessionLocal()` para los updates al row, independiente de la
    sesión que creó el row.

    Cualquier excepción (build-time o runtime) marca el `agent_run` como
    failed antes de re-raisear. `build_content_workflow` puede levantar
    `ConfigurationError` si SQLite no tiene key del provider activo — ese
    error también tiene que terminar en el row failed, sino el run queda
    colgado en 'running' y bloquea retries por 30 min.
    """
    try:
        workflow = build_content_workflow()
        workflow_input = {
            "agent_run_id": agent_run_id,
            "client_id": client_id,
            "weekly_trends": weekly_trends or [],
            "commercial_dates": commercial_dates or [],
            "cycle_focus": cycle_focus,
            "cycle_pillars": cycle_pillars or [],
        }
        session_id = f"agent_run_{agent_run_id}_{uuid.uuid4().hex[:8]}"
        db_meta = SessionLocal()
        try:
            agent_run_repo.set_agno_session_id(db_meta, agent_run_id, session_id)
        finally:
            db_meta.close()
        result = await workflow.arun(input=workflow_input, session_id=session_id)
    except Exception as exc:  # noqa: BLE001
        logger.error(
            "workflow_run_failed",
            agent_run_id=agent_run_id,
            client_id=client_id,
            error=str(exc),
        )
        db_err = SessionLocal()
        try:
            agent_run_repo.mark_failed(db_err, agent_run_id, str(exc))
        finally:
            db_err.close()
        raise

    tokens, cost = _extract_metrics(result)
    db = SessionLocal()
    try:
        agent_run_repo.mark_finished(
            db,
            agent_run_id,
            output_hash=_hash(_safe_dump(result)),
            tokens_used=tokens,
            cost_usd=cost,
        )
        logger.info(
            "workflow_run_finished",
            agent_run_id=agent_run_id,
            workflow=WORKFLOW_NAME,
            session_id=session_id,
            tokens_used=tokens,
            cost_usd=cost,
        )
    finally:
        db.close()


def _extract_metrics(result: Any) -> tuple[int | None, float | None]:
    """Extrae tokens + cost del WorkflowRunOutput de Agno.

    Tolerante: si el shape cambia en una versión futura, devolvemos (None, None)
    en lugar de romper. El `agent_run` row queda success-but-no-metrics y
    el operador lo nota en la UI.
    """
    metrics = getattr(result, "metrics", None)
    if metrics is None:
        return None, None
    tokens_in = getattr(metrics, "input_tokens", None)
    tokens_out = getattr(metrics, "output_tokens", None)
    cost = getattr(metrics, "cost", None)
    total: int | None = None
    if isinstance(tokens_in, int) or isinstance(tokens_out, int):
        total = (tokens_in or 0) + (tokens_out or 0) or None
    cost_value = float(cost) if isinstance(cost, (int, float)) and cost else None
    return total, cost_value


def _safe_dump(result: Any) -> dict[str, Any]:
    if hasattr(result, "model_dump"):
        try:
            return dict(result.model_dump(mode="json"))
        except Exception:  # noqa: BLE001
            pass
    return {"repr": repr(result)[:1000]}
