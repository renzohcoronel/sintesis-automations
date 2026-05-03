"""Executors Python para los pasos del Workflow Agno.

Cada executor:
- Recibe `(step_input: StepInput, run_context: RunContext)`.
- Lee/escribe `run_context.session_state` (dict serializable).
- Devuelve `StepOutput(content=...)` que pasa al siguiente paso vía
  `step_input.previous_step_content`.

Convención:
- Los datos crudos (cliente, plan, brand_rules, ciclo) se cargan UNA VEZ
  en `load_context` y viven en `session_state`.
- Cada executor abre su propia `SessionLocal()` y la cierra en finally
  (mismo patrón que el BackgroundTask del trigger).

Pipeline de copy: BATCH primero (un LLM call para todas las piezas con
coherencia narrativa), después RETRY granular per-pieza para las que
fallan validación.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date, datetime, timedelta
from typing import Any

from agno.run import RunContext
from agno.workflow.types import StepInput, StepOutput
from pydantic import BaseModel

from app.core.logging import get_logger
from app.db.models.content_cycle import ContentCycle
from app.db.repositories import (
    agent_run_repo,
    client_repo,
    content_piece_repo,
)
from app.db.session import SessionLocal
from app.knowledge.brand_vault_loader import load_brand_rules
from app.knowledge.brand_vault_parser import BrandRules
from app.schemas.content_piece import BatchCopyOutput, ContentPiece, CopyContent
from app.schemas.service_plan import (
    monthly_to_biweekly_format_mix,
    pieces_per_month_of,
    platforms_of,
)
from app.validators.brand_compliance import validate_brand_compliance
from app.validators.format_validator import validate_format
from app.validators.naming_parser import build as build_naming
from app.validators.rules_hash import compute_rules_hash

logger = get_logger(__name__)


def _state(run_context: RunContext) -> dict[str, Any]:
    """Atajo: devuelve session_state inicializándolo si hace falta."""
    if run_context.session_state is None:
        run_context.session_state = {}
    return run_context.session_state


def _coerce_input(step_input: StepInput) -> dict[str, Any]:
    """`step_input.input` puede ser str/dict/BaseModel/list. Lo normalizamos a dict."""
    raw = step_input.input
    if raw is None:
        return {}
    if isinstance(raw, BaseModel):
        return raw.model_dump(mode="json")
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return {"text": raw}
        return parsed if isinstance(parsed, dict) else {"items": parsed}
    return {"items": raw}


# ---------------------------------------------------------------------------
# load_context: lee plan + brand + okrs, crea cycle, popula session_state.
# ---------------------------------------------------------------------------

def load_context(step_input: StepInput, run_context: RunContext) -> StepOutput:
    payload = _coerce_input(step_input)
    agent_run_id = int(payload["agent_run_id"])
    client_id = int(payload["client_id"])

    db = SessionLocal()
    try:
        client = client_repo.get_by_id(db, client_id)
        if client is None:
            raise ValueError(f"Client {client_id} no existe")
        plan = client.service_plan
        if plan is None:
            raise ValueError(f"Client {client_id} no tiene service_plan asignado")
        monthly_mix: dict[str, dict[str, int]] = dict(plan.format_mix)

        today = date.today()
        cycle_start_raw = payload.get("cycle_start")
        cycle_end_raw = payload.get("cycle_end")
        cycle_start = (
            date.fromisoformat(cycle_start_raw) if cycle_start_raw else today
        )
        cycle_end = (
            date.fromisoformat(cycle_end_raw)
            if cycle_end_raw
            else cycle_start + timedelta(days=14)
        )

        biweekly_format_mix = monthly_to_biweekly_format_mix(monthly_mix, cycle_start)
        biweekly_total = sum(
            c for formats in biweekly_format_mix.values() for c in formats.values()
        )

        cycle = ContentCycle(
            client_id=client_id,
            cycle_start=cycle_start,
            cycle_end=cycle_end,
            status="draft",
        )
        db.add(cycle)
        db.commit()
        db.refresh(cycle)
        agent_run_repo.attach_cycle_id(db, agent_run_id, cycle.id)
        agent_run_repo.set_model_snapshot(
            db,
            agent_run_id,
            {
                "service_plan_slug": plan.slug,
                "includes_copy": plan.includes_copy,
                "resolved_at": datetime.utcnow().isoformat(),
            },
        )

        brand_rules = load_brand_rules(
            db, client_id=client.id, client_slug=client.slug
        )

        okrs_payload = [
            {
                "objective": o.objective,
                "key_result": o.key_result,
                "current_value": o.current_value,
                "target_value": o.target_value,
                "unit": o.unit,
            }
            for o in client.okrs
            if o.is_active
        ]

        cycle_pillars_raw = payload.get("cycle_pillars") or []
        cycle_pillars: list[str] = [
            str(p).strip() for p in cycle_pillars_raw if str(p).strip()
        ]

        state = _state(run_context)
        state.update(
            {
                "agent_run_id": agent_run_id,
                "client_id": client.id,
                "client_slug": client.slug,
                "service_plan_slug": plan.slug,
                "service_plan_id": plan.id,
                "cycle_id": cycle.id,
                "cycle_start": cycle_start.isoformat(),
                "cycle_end": cycle_end.isoformat(),
                "monthly_format_mix": monthly_mix,
                "format_mix": biweekly_format_mix,
                "platforms": platforms_of(biweekly_format_mix),
                "pieces_per_cycle": biweekly_total,
                "pieces_per_month": pieces_per_month_of(monthly_mix),
                "is_first_half_of_month": cycle_start.day <= 15,
                "includes_copy": plan.includes_copy,
                "okrs": okrs_payload,
                "weekly_trends": payload.get("weekly_trends", []),
                "commercial_dates": payload.get("commercial_dates", []),
                "cycle_focus": payload.get("cycle_focus", ""),
                "cycle_pillars": cycle_pillars,
                "brand_rules": asdict(brand_rules),
                "brand_voice_summary": _summarize_brand(brand_rules),
                "skeletons": [],
                "clean_pieces": [],
                "manual_review": [],
                "retry_queue": [],
                "current_retry_id": None,
                "current_retry_violations": [],
            }
        )

        analyst_input = {
            "client_slug": client.slug,
            "service_plan": plan.slug,
            "pieces_per_cycle": state["pieces_per_cycle"],
            "pieces_per_month": state["pieces_per_month"],
            "is_first_half_of_month": state["is_first_half_of_month"],
            "okrs": okrs_payload,
            "weekly_trends": state["weekly_trends"],
            "commercial_dates": state["commercial_dates"],
            "cycle_focus": state["cycle_focus"],
            "cycle_pillars": cycle_pillars,
            "brand_voice_summary": state["brand_voice_summary"],
        }
        return StepOutput(
            content=json.dumps(analyst_input, ensure_ascii=False, default=str),
        )
    finally:
        db.close()


def _summarize_brand(rules: BrandRules) -> dict[str, Any]:
    return {
        "formality_level": rules.formality_level,
        "prohibited_words_count": len(rules.prohibited_words),
        "competitors_excluded_count": len(rules.competitors_not_mentioned),
        "topics_avoided_count": len(rules.topics_avoided),
    }


# ---------------------------------------------------------------------------
# prepare_ideator_input
# ---------------------------------------------------------------------------

def prepare_ideator_input(
    step_input: StepInput, run_context: RunContext
) -> StepOutput:
    state = _state(run_context)
    brief = step_input.previous_step_content
    payload = {
        "brief": brief.model_dump(mode="json") if isinstance(brief, BaseModel) else brief,
        "pieces_per_cycle": state["pieces_per_cycle"],
        "cycle_pillars": state.get("cycle_pillars", []),
        "brand_voice_summary": state["brand_voice_summary"],
    }
    state["strategic_brief"] = payload["brief"]
    return StepOutput(content=json.dumps(payload, ensure_ascii=False, default=str))


# ---------------------------------------------------------------------------
# prepare_calendarizer_input
# ---------------------------------------------------------------------------

def prepare_calendarizer_input(
    step_input: StepInput, run_context: RunContext
) -> StepOutput:
    from app.schemas.strategic_brief import ContentIdeas

    state = _state(run_context)
    raw = step_input.previous_step_content
    if isinstance(raw, ContentIdeas):
        ideas = [idea.model_dump(mode="json") for idea in raw.ideas]
    elif isinstance(raw, BaseModel):
        ideas = raw.model_dump(mode="json").get("ideas", [])
    elif isinstance(raw, dict):
        ideas = raw.get("ideas", [])
    else:
        ideas = []
    state["ideas"] = ideas

    payload = {
        "ideas": ideas,
        "format_mix": state["format_mix"],
        "pieces_per_cycle": state["pieces_per_cycle"],
        "cycle_start": state["cycle_start"],
        "cycle_end": state["cycle_end"],
        "is_first_half_of_month": state["is_first_half_of_month"],
        "commercial_dates": state["commercial_dates"],
        "okrs": state["okrs"],
        "cycle_pillars": state.get("cycle_pillars", []),
        "key_themes": (state.get("strategic_brief") or {}).get("key_themes", []),
    }
    return StepOutput(content=json.dumps(payload, ensure_ascii=False, default=str))


# ---------------------------------------------------------------------------
# persist_skeleton: parsea output del calendarizer, naming + tag índice.
# ---------------------------------------------------------------------------

def persist_skeleton(
    step_input: StepInput, run_context: RunContext
) -> StepOutput:
    state = _state(run_context)
    raw = step_input.previous_step_content
    pieces_raw: list[dict[str, Any]]
    if isinstance(raw, BaseModel):
        pieces_raw = list(raw.model_dump(mode="json").get("pieces", []))
    elif isinstance(raw, dict):
        pieces_raw = list(raw.get("pieces", []))
    else:
        pieces_raw = []

    skeletons: list[dict[str, Any]] = []
    for idx, piece_dict in enumerate(pieces_raw):
        piece = ContentPiece.model_validate(piece_dict)
        piece = _attach_naming(piece, state["client_slug"])
        skeletons.append({"skeleton_id": idx, **piece.model_dump(mode="json")})

    state["skeletons"] = skeletons
    logger.info(
        "skeletons_loaded_into_state",
        cycle_id=state["cycle_id"],
        skeletons_count=len(skeletons),
    )
    return StepOutput(content={"skeletons_count": len(skeletons)})


# ---------------------------------------------------------------------------
# prepare_batch_input: input para el copy_batch_generator.
# ---------------------------------------------------------------------------

def prepare_batch_input(
    step_input: StepInput, run_context: RunContext
) -> StepOutput:
    state = _state(run_context)
    payload = {
        "client_slug": state["client_slug"],
        "brand_voice_summary": state["brand_voice_summary"],
        "cycle_pillars": state.get("cycle_pillars", []),
        "strategic_brief": state.get("strategic_brief", {}),
        "commercial_dates": state["commercial_dates"],
        "skeletons": [
            {
                "skeleton_id": s["skeleton_id"],
                "date": s["date"],
                "platform": s["platform"],
                "pillar": s["pillar"],
                "format": s["format"],
                "theme": s["theme"],
            }
            for s in state["skeletons"]
        ],
    }
    return StepOutput(content=json.dumps(payload, ensure_ascii=False, default=str))


# ---------------------------------------------------------------------------
# merge_and_validate_batch: aplica los CopyContent del batch a las skeletons,
# valida cada una, separa clean / retry queue.
# ---------------------------------------------------------------------------

def merge_and_validate_batch(
    step_input: StepInput, run_context: RunContext
) -> StepOutput:
    state = _state(run_context)
    raw = step_input.previous_step_content

    contents_by_id: dict[int, CopyContent] = {}
    parse_error: str | None = None
    try:
        if isinstance(raw, BatchCopyOutput):
            batch = raw
        elif isinstance(raw, BaseModel):
            batch = BatchCopyOutput.model_validate(raw.model_dump(mode="json"))
        elif isinstance(raw, dict):
            batch = BatchCopyOutput.model_validate(raw)
        elif isinstance(raw, str):
            batch = BatchCopyOutput.model_validate_json(raw)
        else:
            batch = BatchCopyOutput(contents=[])
            parse_error = (
                f"copy_batch_generator output con shape inesperada: "
                f"{type(raw).__name__}"
            )
    except Exception as exc:  # noqa: BLE001
        # No rompemos el step: marcamos todas las skeletons como retry.
        batch = BatchCopyOutput(contents=[])
        parse_error = f"copy_batch_generator devolvió payload no parseable: {exc}"

    for content in batch.contents:
        contents_by_id[content.skeleton_id] = content

    if parse_error:
        logger.warning(
            "batch_copy_parse_failed",
            cycle_id=state.get("cycle_id"),
            reason=parse_error,
        )

    brand_rules = BrandRules(**state["brand_rules"])
    clean: list[dict[str, Any]] = []
    retry_queue: list[dict[str, Any]] = []

    for skeleton in state["skeletons"]:
        sid = int(skeleton["skeleton_id"])
        matched = contents_by_id.get(sid)
        if matched is None:
            # El batch no produjo copy para esta skeleton — se va a retry con
            # violación sintética para que la corrija.
            entry = dict(skeleton)
            entry["copy"] = None
            entry["cta"] = None
            entry["hashtags"] = []
            entry["design_notes"] = None
            entry["violations"] = [
                "El batch no produjo copy para esta pieza. Generala desde cero."
            ]
            entry["attempts"] = 1
            retry_queue.append(entry)
            continue

        merged = _merge_skeleton_with_content(skeleton, matched, state["client_slug"])
        violations = _run_validators_dict(merged, brand_rules, state["client_slug"])

        merged["violations"] = violations
        merged["attempts"] = 1
        if violations:
            retry_queue.append(merged)
        else:
            clean.append(merged)

    state["clean_pieces"] = clean
    state["retry_queue"] = retry_queue
    state["manual_review"] = []

    logger.info(
        "batch_validated",
        cycle_id=state.get("cycle_id"),
        clean=len(clean),
        retry_queue=len(retry_queue),
    )
    return StepOutput(
        content={
            "clean": len(clean),
            "retry_queue": len(retry_queue),
        }
    )


def _merge_skeleton_with_content(
    skeleton: dict[str, Any], content: CopyContent, client_slug: str
) -> dict[str, Any]:
    merged = dict(skeleton)
    merged["copy"] = content.copy
    merged["cta"] = content.cta
    merged["hashtags"] = list(content.hashtags)
    merged["design_notes"] = content.design_notes
    piece = ContentPiece.model_validate(
        {k: v for k, v in merged.items() if k != "skeleton_id"}
    )
    piece = _attach_naming(piece, client_slug)
    merged.update(piece.model_dump(mode="json"))
    merged["skeleton_id"] = skeleton["skeleton_id"]
    return merged


def _run_validators_dict(
    merged: dict[str, Any], brand_rules: BrandRules, client_slug: str
) -> list[str]:
    piece = ContentPiece.model_validate(
        {k: v for k, v in merged.items() if k != "skeleton_id"}
    )
    brand_result = validate_brand_compliance(piece, brand_rules)
    format_result = validate_format(piece, client_slug=client_slug)
    return brand_result.violations + format_result.violations


# ---------------------------------------------------------------------------
# pop_next_retry: saca la próxima pieza del retry_queue → current_retry.
# ---------------------------------------------------------------------------

def pop_next_retry(step_input: StepInput, run_context: RunContext) -> StepOutput:
    state = _state(run_context)
    queue: list[dict[str, Any]] = state.get("retry_queue", [])
    if not queue:
        state["current_retry_id"] = None
        state["current_retry_violations"] = []
        return StepOutput(content={"has_more": False})
    next_piece = queue.pop(0)
    state["retry_queue"] = queue
    state["current_retry_id"] = int(next_piece["skeleton_id"])
    state["current_retry_violations"] = list(next_piece.get("violations", []))
    state["current_retry_attempts"] = int(next_piece.get("attempts", 1))
    state.setdefault("retry_workspace", {})[
        str(next_piece["skeleton_id"])
    ] = next_piece
    return StepOutput(content={"has_more": True, "skeleton_id": next_piece["skeleton_id"]})


# ---------------------------------------------------------------------------
# prepare_retry_input: input para el copy_generator (single, retry mode).
# ---------------------------------------------------------------------------

def prepare_retry_input(
    step_input: StepInput, run_context: RunContext
) -> StepOutput:
    state = _state(run_context)
    sid = state["current_retry_id"]
    workspace = state.get("retry_workspace", {})
    piece = workspace.get(str(sid), {})
    siblings = [
        {
            "skeleton_id": p["skeleton_id"],
            "date": p["date"],
            "platform": p["platform"],
            "pillar": p["pillar"],
            "format": p["format"],
            "theme": p["theme"],
            "copy": p.get("copy"),
            "cta": p.get("cta"),
            "hashtags": p.get("hashtags", []),
        }
        for p in state.get("clean_pieces", [])
    ]
    payload = {
        "client_slug": state["client_slug"],
        "brand_voice_summary": state["brand_voice_summary"],
        "piece": {
            k: piece.get(k)
            for k in (
                "skeleton_id",
                "date",
                "platform",
                "pillar",
                "format",
                "theme",
                "copy",
                "cta",
                "hashtags",
                "design_notes",
            )
        },
        "feedback_from_validators": state.get("current_retry_violations", []),
        "siblings": siblings,
    }
    return StepOutput(content=json.dumps(payload, ensure_ascii=False, default=str))


# ---------------------------------------------------------------------------
# merge_and_validate_single: aplica el output del copy_generator a la pieza
# del retry, valida; si pasa va a clean, si falla y attempts<MAX vuelve al
# queue, si falla y attempts==MAX va a manual_review.
# ---------------------------------------------------------------------------

MAX_RETRY_ATTEMPTS = 2


def merge_and_validate_single(
    step_input: StepInput, run_context: RunContext
) -> StepOutput:
    state = _state(run_context)
    sid = state["current_retry_id"]
    workspace = state.get("retry_workspace", {})
    piece = dict(workspace.get(str(sid), {}))
    raw = step_input.previous_step_content

    parse_error: str | None = None
    content: CopyContent | None = None
    try:
        if isinstance(raw, CopyContent):
            content = raw
        elif isinstance(raw, BaseModel):
            content = CopyContent.model_validate(raw.model_dump(mode="json"))
        elif isinstance(raw, dict):
            content = CopyContent.model_validate(raw)
        elif isinstance(raw, str):
            content = CopyContent.model_validate_json(raw)
        else:
            parse_error = (
                f"copy_generator (retry) output con shape inesperada: "
                f"{type(raw).__name__}"
            )
    except Exception as exc:  # noqa: BLE001
        parse_error = f"copy_generator (retry) devolvió payload no parseable: {exc}"

    attempts = int(piece.get("attempts", 1)) + 1
    piece["attempts"] = attempts

    brand_rules = BrandRules(**state["brand_rules"])
    if content is None:
        violations = [parse_error or "Output ausente"]
    else:
        merged = _merge_skeleton_with_content(piece, content, state["client_slug"])
        merged["attempts"] = attempts
        piece = merged
        violations = _run_validators_dict(piece, brand_rules, state["client_slug"])

    piece["violations"] = violations
    workspace[str(sid)] = piece
    state["retry_workspace"] = workspace

    if not violations:
        state.setdefault("clean_pieces", []).append(piece)
        del workspace[str(sid)]
        state["retry_workspace"] = workspace
        outcome = "clean"
    elif attempts >= MAX_RETRY_ATTEMPTS + 1:
        state.setdefault("manual_review", []).append(piece)
        del workspace[str(sid)]
        state["retry_workspace"] = workspace
        outcome = "manual_review"
    else:
        # Re-encolá al final del retry_queue para otro intento.
        state.setdefault("retry_queue", []).append(piece)
        outcome = "requeued"

    logger.info(
        "retry_attempt_finished",
        cycle_id=state.get("cycle_id"),
        skeleton_id=sid,
        attempts=attempts,
        outcome=outcome,
        violations_count=len(violations),
    )
    return StepOutput(
        content={
            "skeleton_id": sid,
            "outcome": outcome,
            "attempts": attempts,
            "violations": violations,
        }
    )


# ---------------------------------------------------------------------------
# apply_naming_to_skeletons: para planes !includes_copy, naming + persistencia.
# ---------------------------------------------------------------------------

def apply_naming_to_skeletons(
    step_input: StepInput, run_context: RunContext
) -> StepOutput:
    state = _state(run_context)
    state["clean_pieces"] = list(state.get("skeletons", []))
    state["manual_review"] = []
    state["retry_queue"] = []
    return StepOutput(content={"skeletons_to_persist": len(state["clean_pieces"])})


# ---------------------------------------------------------------------------
# persist_all: commit-per-piece de clean + manual_review.
# ---------------------------------------------------------------------------

def persist_all(step_input: StepInput, run_context: RunContext) -> StepOutput:
    state = _state(run_context)
    brand_rules = BrandRules(**state["brand_rules"])
    cycle_id = int(state["cycle_id"])

    persisted_clean = 0
    persisted_manual = 0

    db = SessionLocal()
    try:
        for entry in state.get("clean_pieces", []):
            _persist_one(db, cycle_id, entry, brand_rules, status="borrador_ia")
            persisted_clean += 1
        for entry in state.get("manual_review", []):
            _persist_one(
                db,
                cycle_id,
                entry,
                brand_rules,
                status="requiere_revision_manual",
            )
            persisted_manual += 1
    finally:
        db.close()

    logger.info(
        "pieces_persisted_bulk",
        cycle_id=cycle_id,
        clean=persisted_clean,
        manual_review=persisted_manual,
    )
    return StepOutput(
        content={"clean": persisted_clean, "manual_review": persisted_manual}
    )


def _persist_one(
    db: Any,
    cycle_id: int,
    entry: dict[str, Any],
    brand_rules: BrandRules,
    status: str,
) -> None:
    piece = ContentPiece.model_validate(
        {k: v for k, v in entry.items() if k not in {"skeleton_id", "violations", "attempts"}}
    )
    rules_hash = compute_rules_hash(brand_rules, str(piece.platform))
    content_piece_repo.create(
        db,
        cycle_id=cycle_id,
        date=piece.date,
        platform=str(piece.platform),
        pillar=str(piece.pillar),
        format=str(piece.format),
        theme=piece.theme,
        title=piece.title,
        copy=piece.copy,
        cta=piece.cta,
        hashtags=list(piece.hashtags),
        design_notes=piece.design_notes,
        status=status,
        violations=list(entry.get("violations", [])),
        validators_rules_hash=rules_hash,
    )


# ---------------------------------------------------------------------------
# end_conditions / evaluators
# ---------------------------------------------------------------------------

def retry_queue_empty(outputs: list[StepOutput]) -> bool:
    """End condition del Loop de retry: True cuando ya no hay piezas pendientes."""
    if not outputs:
        return False
    last = outputs[-1]
    return isinstance(last.content, dict) and last.content.get("has_more") is False


def plan_includes_copy(step_input: StepInput) -> bool:
    raw: Any = step_input
    sess = getattr(raw, "workflow_session", None)
    if sess is not None and getattr(sess, "session_state", None) is not None:
        return bool(sess.session_state.get("includes_copy", True))
    return True


def has_pending_retries(step_input: StepInput) -> bool:
    """Evaluator del Condition que envuelve el retry_loop.

    Solo entra al loop si `merge_and_validate_batch` dejó algo en el
    `retry_queue` — evita que el loop corra 1 iteración fantasma cuando el
    batch resolvió todo limpio (Agno Loop ejecuta su body una vez antes de
    chequear `end_condition`).
    """
    raw: Any = step_input
    sess = getattr(raw, "workflow_session", None)
    if sess is None or getattr(sess, "session_state", None) is None:
        return False
    queue = sess.session_state.get("retry_queue") or []
    return len(queue) > 0


# ---------------------------------------------------------------------------
# finalize
# ---------------------------------------------------------------------------

def finalize(step_input: StepInput, run_context: RunContext) -> StepOutput:
    state = _state(run_context)
    clean = len(state.get("clean_pieces", []))
    manual = len(state.get("manual_review", []))
    logger.info(
        "workflow_finalized",
        cycle_id=state.get("cycle_id"),
        clean=clean,
        manual_review=manual,
    )
    return StepOutput(
        content={
            "cycle_id": state.get("cycle_id"),
            "clean": clean,
            "manual_review": manual,
        }
    )


# ---------------------------------------------------------------------------
# helpers privados
# ---------------------------------------------------------------------------

def _attach_naming(piece: ContentPiece, client_slug: str) -> ContentPiece:
    pillar = str(piece.pillar)
    title = build_naming(piece.date, client_slug, pillar, piece.format)
    return piece.model_copy(update={"title": title})
