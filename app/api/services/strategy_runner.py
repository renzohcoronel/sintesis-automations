"""Helper compartido por los triggers HTTP/UI:

- Crea el `agent_run` row sincrónicamente (la UI lo necesita para el primer poll).
- Invoca el Workflow Agno en background y mapea su `WorkflowRunOutput` al row.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, timedelta
from typing import Any, cast

from sqlalchemy.orm import Session

from app.api.services.run_event_bus import bus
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

    Pensado para ser llamado desde un BackgroundTask — abre su propia
    `SessionLocal()` para los updates al row, independiente de la sesión
    que creó el row.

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
        # stream=True nos da el AsyncIterator de eventos tipados (StepStarted,
        # StepCompleted, etc.) en tiempo real. Los publicamos al bus para el
        # endpoint SSE; el último WorkflowCompleted trae el WorkflowRunOutput
        # completo con metrics, equivalente al return del modo no-stream.
        #
        # También coleccionamos errores LLM (RunError per-agente, StepError,
        # WorkflowError) — Agno los swallowea internamente cuando un agente
        # falla por rate limit / auth, así que sin esto el run aparece como
        # success aunque haya generado 0 piezas. Los usamos abajo para decidir
        # success vs failed.
        result: Any = None
        workflow_error: str | None = None
        agent_errors: list[dict[str, str]] = []
        empty_agent_outputs: list[str] = []
        gate_aborts: list[str] = []
        event_count = 0
        last_event_kind: str | None = None
        try:
            async for event in workflow.arun(
                input=workflow_input,
                session_id=session_id,
                stream=True,
                stream_events=True,
            ):
                event_count += 1
                event_kind = getattr(event, "event", None)
                last_event_kind = event_kind
                bus.publish(agent_run_id, _serialize_event(event))
                if event_kind == "WorkflowCompleted":
                    result = getattr(event, "run_output", None) or event
                elif event_kind == "WorkflowError":
                    workflow_error = str(getattr(event, "error", "") or "WorkflowError")
                elif event_kind in ("RunError", "StepError"):
                    agent_errors.append(_summarize_error_event(event))
                elif event_kind == "StepCompleted":
                    name = _agent_step_with_empty_output(event)
                    if name is not None:
                        empty_agent_outputs.append(name)
                    abort_msg = _gate_abort_message(event)
                    if abort_msg is not None:
                        gate_aborts.append(abort_msg)
        finally:
            bus.close(agent_run_id)
        logger.info(
            "workflow_stream_drained",
            agent_run_id=agent_run_id,
            event_count=event_count,
            last_event_kind=last_event_kind,
            got_completed=result is not None,
        )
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

    # Decisión success vs failed:
    # - WorkflowError (Agno cortó el run con excepción) → failed.
    # - WorkflowCompleted pero finalize devolvió 0 piezas (clean=0 y manual=0)
    #   → failed. Es el caso típico de rate-limit / auth: cada agente devuelve
    #   None, los executors plowean con dicts vacíos, y el workflow termina
    #   "ok" con 0 piezas. Sin esto la UI muestra success y el operador queda
    #   sin idea de qué pasó.
    pieces_total = _extract_pieces_total(result)
    # `gate_aborts` del stream puede llegar vacío si Agno no emite StepCompleted
    # con `step_response` para steps que retornan `stop=True` — extraemos
    # también del WorkflowRunOutput.step_results, que sí los persiste.
    gate_aborts.extend(_extract_gate_aborts_from_result(result))
    failure_message = _build_failure_message(
        workflow_error=workflow_error,
        agent_errors=agent_errors,
        empty_agent_outputs=empty_agent_outputs,
        gate_aborts=gate_aborts,
        pieces_total=pieces_total,
        result_present=result is not None,
    )

    db = SessionLocal()
    try:
        if failure_message is not None:
            agent_run_repo.mark_failed(db, agent_run_id, failure_message)
            logger.warning(
                "workflow_run_marked_failed",
                agent_run_id=agent_run_id,
                workflow=WORKFLOW_NAME,
                session_id=session_id,
                pieces_total=pieces_total,
                agent_errors_count=len(agent_errors),
                reason=failure_message[:200],
            )
        else:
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
                pieces_total=pieces_total,
            )
    finally:
        db.close()


_KNOWN_AGENT_STEPS = {
    "context_analyst",
    "ideator",
    "calendarizer",
    "copy_batch_generator",
    "copy_generator_retry",
}


def _summarize_error_event(event: Any) -> dict[str, str]:
    """Saca la info útil de un RunError/StepError event para mensaje de error."""
    return {
        "step": str(getattr(event, "step_name", "") or "?"),
        "agent": str(getattr(event, "agent_name", "") or ""),
        "error_type": str(getattr(event, "error_type", "") or ""),
        "error": str(
            getattr(event, "error", None)
            or getattr(event, "content", None)
            or "(sin detalle)"
        ),
    }


def _extract_gate_aborts_from_result(result: Any) -> list[str]:
    """Lee `WorkflowRunOutput.step_results` y devuelve mensajes de gates fallados.

    `step_results` es la fuente autoritativa post-run: persiste los StepOutput
    de todos los steps top-level (incluyendo gates con `stop=True` /
    `success=False`). Lo usamos como complemento del stream porque Agno no
    siempre emite `StepCompleted` con `step_response` cuando un step pide
    early termination.
    """
    if result is None:
        return []
    step_results = getattr(result, "step_results", None) or []
    aborts: list[str] = []
    for step in step_results:
        # step_results puede traer listas anidadas (Loops/Parallels). Los
        # gates son top-level, así que solo nos interesan los StepOutput
        # planos.
        if isinstance(step, list):
            continue
        step_name = getattr(step, "step_name", None)
        if not isinstance(step_name, str) or not step_name.startswith("gate_"):
            continue
        success = getattr(step, "success", True)
        if success:
            continue
        error = getattr(step, "error", None)
        aborts.append(f"{step_name}: {error}" if error else f"{step_name} abortó")
    return aborts


def _gate_abort_message(event: Any) -> str | None:
    """Devuelve el mensaje de abort si un step `gate_*` cortó el workflow.

    Los gates retornan `StepOutput(stop=True, success=False, error=...)`. Agno
    expone ese StepOutput en `event.step_response`. Lo aprovechamos para
    propagar el motivo al `error_message` del row sin depender de excepciones.
    """
    step_name = getattr(event, "step_name", None)
    if not isinstance(step_name, str) or not step_name.startswith("gate_"):
        return None
    response = getattr(event, "step_response", None)
    if response is None:
        return None
    success = getattr(response, "success", True)
    if success:
        return None
    error = getattr(response, "error", None)
    return f"{step_name}: {error}" if error else f"{step_name} abortó el workflow"


def _agent_step_with_empty_output(event: Any) -> str | None:
    """Devuelve el step_name si un step de agente terminó con content vacío.

    Caso típico: el LLM devolvió texto que no parsea contra el output_schema
    Pydantic. Agno no levanta excepción ni emite StepError; el step termina
    "ok" con `content=None`. La señal río abajo es 0 piezas, sin pista de
    quién falló. Acá la capturamos con nombre y orden, para que el mensaje
    de error pueda decir "el ideator no devolvió output utilizable".
    """
    step_name = getattr(event, "step_name", None)
    if step_name not in _KNOWN_AGENT_STEPS:
        return None
    content = getattr(event, "content", None)
    if content is None:
        return str(step_name)
    if isinstance(content, str) and not content.strip():
        return str(step_name)
    return None


def _extract_pieces_total(result: Any) -> int | None:
    """Saca `clean + manual_review` del output de finalize.

    Devuelve `None` si el shape no es reconocible — en ese caso no decidimos
    failed por contar piezas, solo por errores explícitos.
    """
    if result is None:
        return None
    content = getattr(result, "content", result)
    if isinstance(content, dict):
        clean = content.get("clean")
        manual = content.get("manual_review")
        if isinstance(clean, int) and isinstance(manual, int):
            return clean + manual
    return None


def _build_failure_message(
    *,
    workflow_error: str | None,
    agent_errors: list[dict[str, str]],
    empty_agent_outputs: list[str],
    gate_aborts: list[str],
    pieces_total: int | None,
    result_present: bool,
) -> str | None:
    """Decide si el run debe marcarse failed y arma un mensaje legible.

    Devuelve `None` si el run debe marcarse success.
    """
    if workflow_error:
        return f"Workflow abortado por Agno: {workflow_error}"

    if gate_aborts:
        # Un gate cortó el workflow temprano (ej. context_analyst sin
        # StrategicBrief parseable). El mensaje del gate ya explica la causa.
        return "Workflow detenido en un gate. " + " · ".join(gate_aborts)

    if not result_present:
        # No vimos WorkflowCompleted ni WorkflowError — el stream cortó raro.
        suffix = _format_agent_errors(agent_errors) if agent_errors else ""
        return "El workflow no emitió WorkflowCompleted." + suffix

    if pieces_total == 0:
        # Tres niveles de detalle, en orden de utilidad:
        #   1. Errores LLM explícitos (RunError/StepError) — Agno los emitió.
        #   2. Agentes con content vacío — schema parse falló silenciosamente.
        #   3. Sin info — caer al genérico.
        if agent_errors:
            return "El workflow terminó sin generar piezas." + _format_agent_errors(
                agent_errors
            )
        if empty_agent_outputs:
            return (
                "El workflow terminó sin generar piezas. "
                + _format_empty_outputs(empty_agent_outputs)
            )
        return (
            "El workflow terminó sin generar piezas y no se registraron errores "
            "LLM explícitos. Revisá los logs del server."
        )

    return None


def _format_empty_outputs(steps: list[str]) -> str:
    """Mensaje legible para agentes con output vacío (schema parse failure)."""
    seen: list[str] = []
    for s in steps:
        if s not in seen:
            seen.append(s)
    pretty = ", ".join(seen)
    return (
        f"Estos agentes no devolvieron output parseable contra su schema: "
        f"{pretty}. Causa típica: el LLM devolvió texto que no matchea el "
        f"Pydantic esperado (revisá el chat del run para ver la respuesta cruda)."
    )


def _format_agent_errors(errors: list[dict[str, str]]) -> str:
    """Render de errores LLM para el `error_message` del row."""
    parts: list[str] = []
    for err in errors[:5]:
        label = err.get("step") or err.get("agent") or "agente"
        etype = err.get("error_type") or ""
        detail = err.get("error", "")[:200]
        if etype:
            parts.append(f"{label} ({etype}): {detail}")
        else:
            parts.append(f"{label}: {detail}")
    rendered = " · ".join(parts)
    if len(errors) > 5:
        rendered += f" · (+{len(errors) - 5} errores más)"
    return f" Errores LLM: {rendered}"


def _serialize_event(event: Any) -> dict[str, Any]:
    """Convierte un evento Agno a dict liviano para SSE.

    Los eventos son dataclasses con `to_dict()` (Agno lo provee). Si por
    alguna razón faltara, caemos a un repr para no romper el stream.
    """
    if hasattr(event, "to_dict"):
        try:
            return cast(dict[str, Any], event.to_dict())
        except Exception:  # noqa: BLE001
            pass
    return {"event": getattr(event, "event", "Unknown"), "repr": repr(event)[:500]}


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
