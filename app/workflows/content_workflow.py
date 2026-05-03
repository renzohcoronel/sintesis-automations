"""Workflow Agno: pipeline biweekly content.

Pasos:
1. load_context (executor) — lee plan + brand + okrs, crea cycle.
2. context_analyst (Agent LLM) — produce StrategicBrief.
3. prepare_ideator_input (executor).
4. ideator (Agent LLM) — produce ContentIdeas.
5. prepare_calendarizer_input (executor).
6. calendarizer (Agent LLM) — produce CalendarizerOutput (skeletons).
7. persist_skeleton (executor) — naming + popula `skeletons` en session_state.
8. Condition `plan.includes_copy`:
   - then:
       prepare_batch_input → copy_batch_generator (Agent LLM, BATCH coherente)
       merge_and_validate_batch → separa clean / retry_queue
       Loop retry_failed (max=200, end=retry_queue_empty):
           pop_next_retry
           prepare_retry_input → copy_generator (Agent LLM, single retry)
           merge_and_validate_single (puede re-encolar hasta MAX_RETRY_ATTEMPTS)
   - else_steps:
       apply_naming_to_skeletons (executor) — planes sin copy.
9. persist_all (executor) — commit-per-piece de clean + manual_review.
10. finalize (executor).

El BackgroundTask `run_workflow_for_run` invoca `workflow.arun(...)`,
extrae tokens+cost del `WorkflowRunOutput.metrics` y los persiste en
`agent_runs` al cierre.
"""

from __future__ import annotations

from typing import Any, cast

from agno.db.sqlite import SqliteDb
from agno.workflow import Condition, Loop, Step, Workflow

from app.agents.base import resolve_runtime_settings
from app.agents.content.calendarizer import build_calendarizer
from app.agents.content.context_analyst import build_context_analyst
from app.agents.content.copy_batch_generator import build_copy_batch_generator
from app.agents.content.copy_generator import build_copy_generator
from app.agents.content.ideator import build_ideator
from app.config import settings
from app.db.session import SessionLocal
from app.workflows.executors import (
    apply_naming_to_skeletons,
    finalize,
    gate_after_calendarizer,
    gate_after_context_analyst,
    gate_after_ideator,
    has_pending_retries,
    load_context,
    merge_and_validate_batch,
    merge_and_validate_single,
    persist_all,
    persist_skeleton,
    plan_includes_copy,
    pop_next_retry,
    prepare_batch_input,
    prepare_calendarizer_input,
    prepare_ideator_input,
    prepare_retry_input,
    retry_queue_empty,
)

WORKFLOW_NAME = "biweekly-content"
WORKFLOW_ID = "biweekly_content"


def _agno_db() -> SqliteDb:
    """SqliteDb apuntando al mismo `data/app.db`. Agno crea sus tablas
    propias (sessions, metrics, traces) sin colisionar con las nuestras."""
    db_url = settings.DATABASE_URL
    if db_url.startswith("sqlite:///"):
        db_file = db_url.replace("sqlite:///", "", 1)
    elif db_url.startswith("sqlite+pysqlite:///"):
        db_file = db_url.replace("sqlite+pysqlite:///", "", 1)
    else:
        db_file = "data/agno.db"
    return SqliteDb(db_file=db_file)


def build_content_workflow() -> Workflow:
    """Construye el workflow con un snapshot fresco de settings por agente.

    Cada agente recibe su propia tupla `(api_key, model_id, provider)`. Es
    importante NO compartir la api_key del primer call: con override env
    por-agente (`AGENT_MODEL_COPY_GENERATOR=openai:gpt-4o`) cada agente puede
    necesitar un provider distinto y por lo tanto una key distinta.
    """
    db = SessionLocal()
    try:
        analyst_key, analyst_model, analyst_provider = resolve_runtime_settings(
            db, "context_analyst"
        )
        ideator_key, ideator_model, ideator_provider = resolve_runtime_settings(
            db, "ideator"
        )
        cal_key, cal_model, cal_provider = resolve_runtime_settings(
            db, "calendarizer"
        )
        batch_key, batch_model, batch_provider = resolve_runtime_settings(
            db, "copy_batch_generator"
        )
        retry_key, retry_model, retry_provider = resolve_runtime_settings(
            db, "copy_generator"
        )
    finally:
        db.close()

    context_analyst = build_context_analyst(
        api_key=analyst_key, model_override=analyst_model, provider=analyst_provider
    )
    ideator = build_ideator(
        api_key=ideator_key, model_override=ideator_model, provider=ideator_provider
    )
    calendarizer = build_calendarizer(
        api_key=cal_key, model_override=cal_model, provider=cal_provider
    )
    copy_batch = build_copy_batch_generator(
        api_key=batch_key, model_override=batch_model, provider=batch_provider
    )
    copy_retry = build_copy_generator(
        api_key=retry_key, model_override=retry_model, provider=retry_provider
    )

    def _exec(fn: Any, *, feeds: str | None = None) -> Any:
        """Wrapper de executor.

        - Sin `feeds`: passthrough (Agno introspecta `run_context` runtime).
        - Con `feeds=<agent_step_name>`: tras ejecutar `fn`, publica al bus
          un evento sintético `AgentInputPrepared` con el content como input
          del próximo agente. Lo consume el chat live para mostrar el prompt
          que va a recibir el LLM antes de que termine de responder.
        """
        if feeds is None:
            return cast(Any, fn)

        from app.api.services.run_event_bus import bus as _bus

        def wrapper(step_input: Any, run_context: Any = None) -> Any:
            result = fn(step_input, run_context) if run_context is not None else fn(step_input)
            try:
                state = getattr(run_context, "session_state", None) or {}
                agent_run_id = state.get("agent_run_id") if isinstance(state, dict) else None
                content = getattr(result, "content", None)
                if agent_run_id is not None and content is not None:
                    _bus.publish(
                        int(agent_run_id),
                        {
                            "event": "AgentInputPrepared",
                            "step_name": feeds,
                            "content": content if isinstance(content, str) else str(content),
                        },
                    )
            except Exception:  # noqa: BLE001
                pass  # nunca rompemos el workflow por un evento del chat
            return result

        return cast(Any, wrapper)

    retry_loop = Loop(
        name="retry_failed_pieces",
        max_iterations=200,
        end_condition=retry_queue_empty,
        steps=[
            Step(name="pop_next_retry", executor=_exec(pop_next_retry)),
            Step(
                name="prepare_retry_input",
                executor=_exec(prepare_retry_input, feeds="copy_generator_retry"),
            ),
            Step(name="copy_generator_retry", agent=copy_retry),
            Step(
                name="merge_and_validate_single",
                executor=_exec(merge_and_validate_single),
            ),
        ],
    )

    retry_branch = Condition(
        name="retry_if_pending",
        evaluator=has_pending_retries,
        steps=[retry_loop],
        else_steps=[],
    )

    copy_branch = Condition(
        name="copy_branch",
        evaluator=plan_includes_copy,
        steps=[
            Step(
                name="prepare_batch_input",
                executor=_exec(prepare_batch_input, feeds="copy_batch_generator"),
            ),
            Step(name="copy_batch_generator", agent=copy_batch),
            Step(
                name="merge_and_validate_batch",
                executor=_exec(merge_and_validate_batch),
            ),
            retry_branch,
        ],
        else_steps=[
            Step(
                name="apply_naming_to_skeletons",
                executor=_exec(apply_naming_to_skeletons),
            ),
        ],
    )

    return Workflow(
        id=WORKFLOW_ID,
        name=WORKFLOW_NAME,
        description=(
            "Pipeline quincenal: Analista → Ideador → Calendarizador → "
            "Copy Batch (coherencia) + retry per-pieza para violaciones."
        ),
        db=_agno_db(),
        steps=[
            Step(name="load_context", executor=_exec(load_context, feeds="context_analyst")),
            Step(name="context_analyst", agent=context_analyst),
            Step(
                name="gate_after_context_analyst",
                executor=_exec(gate_after_context_analyst),
            ),
            Step(
                name="prepare_ideator_input",
                executor=_exec(prepare_ideator_input, feeds="ideator"),
            ),
            Step(name="ideator", agent=ideator),
            Step(name="gate_after_ideator", executor=_exec(gate_after_ideator)),
            Step(
                name="prepare_calendarizer_input",
                executor=_exec(prepare_calendarizer_input, feeds="calendarizer"),
            ),
            Step(name="calendarizer", agent=calendarizer),
            Step(
                name="gate_after_calendarizer",
                executor=_exec(gate_after_calendarizer),
            ),
            Step(name="persist_skeleton", executor=_exec(persist_skeleton)),
            copy_branch,
            Step(name="persist_all", executor=_exec(persist_all)),
            Step(name="finalize", executor=_exec(finalize)),
        ],
        store_executor_outputs=True,
        # Solo eventos a nivel Step/Workflow para el chat live; sin esto Agno
        # bubblea tokens de cada LLM (miles por agente) y satura el bus SSE.
        stream_executor_events=False,
        telemetry=False,
    )
