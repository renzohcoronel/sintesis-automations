"""Chat-replay de un workflow run: convierte la sesión Agno en una
conversación visualizable.

La metáfora es un chat grupal donde cada agente LLM es un personaje
con identidad (avatar, color, rol) y los executors Python son mensajes
del "asistente del equipo". La fuente es `agno_sessions.runs` — Agno
serializa todo el detalle del run (steps + metrics + outputs) en ese
campo JSON. Este módulo lo decodifica y lo aplana a una lista de
`ChatMessage` lista para renderizar.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, cast

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.models.agent_run import AgentRun


@dataclass(frozen=True)
class Persona:
    """Identidad visual de un participante del chat."""

    key: str
    emoji: str
    label: str
    color: str  # token: blue / amber / green / pink / orange / gray / red
    role: str  # 'agent' | 'system'


AGENT_PERSONAS: dict[str, Persona] = {
    "context_analyst": Persona(
        "context_analyst", "📊", "La Analista", "blue", "agent"
    ),
    "ideator": Persona("ideator", "💡", "El Creativo", "amber", "agent"),
    "calendarizer": Persona(
        "calendarizer", "📅", "La Planificadora", "green", "agent"
    ),
    "copy_batch_generator": Persona(
        "copy_batch_generator", "✍️", "La Copywriter", "pink", "agent"
    ),
    "copy_generator": Persona(
        "copy_generator", "🔧", "La Copywriter (revisora)", "orange", "agent"
    ),
}

SYSTEM_PERSONA = Persona("system", "🤖", "Asistente del equipo", "gray", "system")
UNKNOWN_AGENT_PERSONA = Persona(
    "unknown", "❓", "Agente desconocido", "gray", "agent"
)


# Mensajes de sistema curados por step_name. Si el step no está en este dict
# el chat usa el step_name crudo — ningún error visual, solo menos personality.
SYSTEM_LABELS: dict[str, str] = {
    "load_context": "Leí plan, brand vault y OKRs. Cycle creado.",
    "prepare_ideator_input": "Pasando brief al ideador…",
    "prepare_calendarizer_input": "Pasando ideas a la planificadora…",
    "persist_skeleton": "Skeletons guardadas en DB.",
    "copy_branch": "Plan incluye copy: entrando al batch de copies.",
    "prepare_batch_input": "Preparando input del batch…",
    "merge_and_validate_batch": "Validé el batch (Brand Compliance + Format).",
    "retry_if_pending": "Hay piezas con violaciones — abriendo retry loop.",
    "retry_failed_pieces": "Iterando retry de piezas con feedback.",
    "pop_next_retry": "Sacando siguiente pieza del retry queue…",
    "prepare_retry_input": "Preparando retry con violaciones + siblings clean…",
    "merge_and_validate_single": "Re-validé pieza tras retry.",
    "apply_naming_to_skeletons": "Aplicado naming (plan sin copy).",
    "persist_all": "Persistí piezas (commit-per-piece).",
    "finalize": "Workflow finalizado.",
    # Gates: validan que el agente anterior produjo un output parseable
    # antes de seguir consumiendo tokens. Si abortan el workflow, son los
    # responsables del fail — el último gate de un run failed se renderiza
    # como chat-msg--error (ver _mark_failing_gate). Wording neutral
    # ("Validación post-X") para que el styling rojo del gate culpable +
    # la card de failure de arriba sean los que comuniquen el fallo.
    "gate_after_context_analyst": "Validación post-analista.",
    "gate_after_ideator": "Validación post-ideador.",
    "gate_after_calendarizer": "Validación post-planificadora.",
}


def personas_for_client() -> dict[str, dict[str, str]]:
    """Mapeo step_name → persona para el JS del chat live (SSE)."""
    return {
        key: {
            "emoji": p.emoji,
            "label": p.label,
            "color": p.color,
            "role": p.role,
        }
        for key, p in AGENT_PERSONAS.items()
    }


def system_persona_for_client() -> dict[str, str]:
    return {
        "emoji": SYSTEM_PERSONA.emoji,
        "label": SYSTEM_PERSONA.label,
        "color": SYSTEM_PERSONA.color,
        "role": SYSTEM_PERSONA.role,
    }


@dataclass
class ChatMessage:
    """Un mensaje del chat: agente o sistema."""

    persona: Persona
    step_name: str
    status: str | None  # COMPLETED / ERROR / RUNNING / PENDING / None
    content: str
    duration_seconds: float | None
    tokens: int | None
    model: str | None
    timestamp: int | None  # epoch seconds
    is_error: bool = False
    # Solo para agentes LLM: el prompt enviado al modelo y banderas para
    # decidir si auto-expandir el detalle (cuando algo salió mal).
    input_text: str | None = None
    raw_output: str | None = None  # respuesta cruda del LLM antes del schema parse
    schema_parse_failed: bool = False


@dataclass
class ChatTimeline:
    """Resultado del replay para una vista."""

    messages: list[ChatMessage]
    run_status: str  # COMPLETED / ERROR / RUNNING / UNKNOWN
    total_duration_seconds: float | None
    total_tokens: int | None
    has_data: bool


def build_chat_timeline(db: Session, run: AgentRun) -> ChatTimeline:
    """Reconstruye el chat de un run desde `agno_sessions`.

    Si el session no existe todavía (run recién creado, Agno aún no escribió)
    devuelve un timeline vacío con `has_data=False`. La UI muestra un placeholder.
    """
    session_id = (run.metadata_json or {}).get("agno_session_id")
    raw = _load_runs_json(db, agent_run_id=run.id, session_id=session_id)
    if not raw:
        return ChatTimeline([], "UNKNOWN", None, None, has_data=False)

    last_run = _last_run_payload(raw)
    if last_run is None:
        return ChatTimeline([], "UNKNOWN", None, None, has_data=False)

    step_results = last_run.get("step_results") or []
    executor_runs = last_run.get("step_executor_runs") or []
    # En Agno, `step_results[].step_run_id` = `step_executor_runs[].run_id`
    # cuando el step es de tipo agente. Indexamos por ahí para enriquecer
    # cada step LLM con su status/tokens/model/content reales.
    executor_by_run_id = {e.get("run_id"): e for e in executor_runs if e}

    messages: list[ChatMessage] = []
    for sr in step_results:
        msg = _step_to_message(sr, executor_by_run_id)
        if msg is not None:
            messages.append(msg)

    # Agentes LLM que corrieron pero no aparecen en step_results
    # (ej. dentro de un Condition que no se expandió, o dentro del retry Loop).
    # Los agregamos al final manteniendo orden cronológico.
    matched_run_ids = {
        sr.get("step_run_id") for sr in step_results if sr.get("step_run_id")
    }
    extras = [
        e
        for e in executor_runs
        if e.get("run_id") not in matched_run_ids and e.get("agent_name")
    ]
    extras.sort(key=lambda e: int(e.get("created_at") or 0))
    for e in extras:
        messages.append(_executor_run_to_message(e))

    metrics = last_run.get("metrics") or {}
    duration = metrics.get("duration") if isinstance(metrics, dict) else None
    run_status = str(last_run.get("status") or "UNKNOWN")
    # `run.status` es el campo de nuestro `agent_runs` (failed/completed/...).
    # Es la fuente autoritativa de "este run rompió" — Agno a veces marca
    # COMPLETED aunque uno de nuestros gates abortó vía exception, así que
    # usamos el valor de DB para decidir si destacamos el gate culpable.
    _mark_failing_gate(messages, run.status)
    return ChatTimeline(
        messages=messages,
        run_status=run_status,
        total_duration_seconds=float(duration) if isinstance(duration, (int, float)) else None,
        total_tokens=run.tokens_used,
        has_data=True,
    )


def _mark_failing_gate(messages: list[ChatMessage], run_status: str | None) -> None:
    """Si el run falló y el último mensaje es un gate, ese gate es el que
    abortó el workflow — flagueamos `is_error` para que el template lo
    renderice destacado. La card de failure de arriba dice qué gate fue,
    pero sin esto en el thread quedan visualmente iguales a los que pasaron.
    """
    if not run_status or run_status.lower() != "failed" or not messages:
        return
    last = messages[-1]
    if last.persona.role == "system" and last.step_name.startswith("gate_"):
        last.is_error = True


def _load_runs_json(
    db: Session, *, agent_run_id: int, session_id: str | None
) -> str | None:
    """Lee el campo `runs` de `agno_sessions`. Acepta lookup por session_id
    explícito o por prefix `agent_run_{id}_` (fallback para runs viejos)."""
    if session_id:
        row = db.execute(
            text("SELECT runs FROM agno_sessions WHERE session_id = :sid"),
            {"sid": session_id},
        ).fetchone()
        if row and row[0]:
            return cast(str, row[0])
    prefix = f"agent_run_{agent_run_id}_%"
    row = db.execute(
        text(
            "SELECT runs FROM agno_sessions "
            "WHERE session_id LIKE :prefix "
            "ORDER BY created_at DESC LIMIT 1"
        ),
        {"prefix": prefix},
    ).fetchone()
    if row and row[0]:
        return cast(str, row[0])
    return None


def _last_run_payload(raw: str) -> dict[str, Any] | None:
    """Decodifica el JSON anidado de `runs`. Agno serializa una lista de runs
    (siempre 1 en nuestro caso) y devuelve la última. Tolerante a doble-encoding
    (ya observado en SQLite) y a payloads malformados — devuelve None en lugar
    de romper la vista."""
    try:
        outer: Any = json.loads(raw)
        while isinstance(outer, str):
            outer = json.loads(outer)
        if not isinstance(outer, list) or not outer:
            return None
        last = outer[-1]
        if isinstance(last, str):
            last = json.loads(last)
        return cast(dict[str, Any], last) if isinstance(last, dict) else None
    except (json.JSONDecodeError, TypeError, ValueError):
        return None


def _step_to_message(
    step: dict[str, Any], executor_by_run_id: dict[str | None, dict[str, Any]]
) -> ChatMessage | None:
    step_name = step.get("step_name") or "unknown_step"
    executor_type = step.get("executor_type")
    duration = _extract_duration(step.get("metrics"))

    if executor_type == "agent":
        run_id = step.get("step_run_id")
        agent_run = executor_by_run_id.get(run_id)
        if agent_run is not None:
            return _executor_run_to_message(agent_run, fallback_step_name=step_name)
        # Agno marcó un step de tipo agent pero no encontramos su executor_run.
        # Renderizamos un placeholder para no perder el step.
        agent_name = step.get("executor_name") or step_name
        persona = AGENT_PERSONAS.get(agent_name, UNKNOWN_AGENT_PERSONA)
        return ChatMessage(
            persona=persona,
            step_name=step_name,
            status=None,
            content=_truncate_content(step.get("content")),
            duration_seconds=duration,
            tokens=None,
            model=None,
            timestamp=None,
        )

    # Executor Python o Condition/Loop wrapper → mensaje de sistema.
    label = SYSTEM_LABELS.get(step_name, step_name)
    return ChatMessage(
        persona=SYSTEM_PERSONA,
        step_name=step_name,
        status=None,
        content=label,
        duration_seconds=duration,
        tokens=None,
        model=None,
        timestamp=None,
    )


def _executor_run_to_message(
    er: dict[str, Any], *, fallback_step_name: str | None = None
) -> ChatMessage:
    agent_name = er.get("agent_name") or "unknown"
    persona = AGENT_PERSONAS.get(agent_name, UNKNOWN_AGENT_PERSONA)
    status = er.get("status")
    metrics = er.get("metrics") or {}
    tokens = None
    if isinstance(metrics, dict):
        ti = metrics.get("input_tokens")
        to = metrics.get("output_tokens")
        if isinstance(ti, int) or isinstance(to, int):
            tokens = (ti or 0) + (to or 0) or None
    duration = _extract_duration(metrics)
    raw_content = er.get("content")
    content_text = _truncate_content(raw_content)
    # `messages[-1] (role=assistant)` es la respuesta CRUDA del LLM antes
    # de que Agno aplique el output_schema. En schema-fail típico, `content`
    # queda None pero acá vemos el texto que el LLM efectivamente dijo —
    # la pista clave para entender qué falló (ej. "no recibí skeletons").
    raw_assistant = _extract_last_assistant_message(er.get("messages"))
    raw_output_text: str | None = None
    if raw_assistant and raw_assistant != content_text:
        raw_output_text = _truncate_content(raw_assistant) or None
    # Schema parse fail: Agno no levanta excepción ni emite ERROR, pero el
    # content queda None/vacío. La razón típica es que el LLM devolvió texto
    # que no matcheó el output_schema Pydantic (ver warning "Failed to convert
    # response to output_schema" en los logs). Lo flagueamos para que el
    # template auto-expanda el input y muestre un aviso.
    schema_failed = (
        str(status).upper() != "ERROR"
        and (raw_content is None or (isinstance(raw_content, str) and not raw_content.strip()))
    )
    return ChatMessage(
        persona=persona,
        step_name=fallback_step_name or agent_name,
        status=str(status) if status else None,
        content=content_text,
        duration_seconds=duration,
        tokens=tokens,
        model=er.get("model"),
        timestamp=int(er["created_at"]) if isinstance(er.get("created_at"), int) else None,
        is_error=str(status).upper() == "ERROR",
        input_text=_format_agent_input(er.get("input")) or None,
        raw_output=raw_output_text,
        schema_parse_failed=schema_failed,
    )


def _format_agent_input(value: Any) -> str:
    """Agno envuelve el StepInput en `{"input_content": "<json string>"}`,
    lo cual deja el payload real con doble encoding (escapes anidados). Para
    que el operador lea el prompt efectivo, des-anidamos: si el shape es
    {"input_content": str}, parseamos el inner JSON y devolvemos eso pretty.
    Si no matchea, caemos al render normal."""
    if isinstance(value, dict) and set(value.keys()) == {"input_content"}:
        inner = value["input_content"]
        if isinstance(inner, str):
            try:
                parsed = json.loads(inner)
                return _truncate_content(parsed)
            except (json.JSONDecodeError, TypeError, ValueError):
                return _truncate_content(inner)
    return _truncate_content(value)


def _extract_last_assistant_message(messages: Any) -> str | None:
    """Devuelve el último `content` de un mensaje con `role=assistant`.

    Tolerante a shape: si no es lista o los items no son dicts, devolvemos None.
    """
    if not isinstance(messages, list):
        return None
    for msg in reversed(messages):
        if isinstance(msg, dict) and msg.get("role") == "assistant":
            content = msg.get("content")
            if isinstance(content, str) and content.strip():
                return content
    return None


def _extract_duration(metrics: Any) -> float | None:
    """metrics es JSON arbitrario de Agno; el campo `duration` puede no existir."""
    if not isinstance(metrics, dict):
        return None
    raw = metrics.get("duration")
    if isinstance(raw, (int, float)):
        return float(raw)
    return None


def _truncate_content(value: Any, *, hard_max: int = 8000) -> str:
    """Devuelve el content como string. La vista lo envuelve en <details> para
    que el usuario lo expanda; truncamos solo en el extremo (>8k chars) para
    no inflar la página con outputs raros (binarios, repr de listas grandes)."""
    if value is None:
        return ""
    text_value: str
    if isinstance(value, str):
        text_value = value
    else:
        try:
            text_value = json.dumps(value, ensure_ascii=False, indent=2)
        except (TypeError, ValueError):
            text_value = repr(value)
    if len(text_value) > hard_max:
        return (
            text_value[:hard_max]
            + f"\n\n… [truncado, {len(text_value) - hard_max} chars omitidos]"
        )
    return text_value
