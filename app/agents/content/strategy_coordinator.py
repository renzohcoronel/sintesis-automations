"""Strategy Coordinator: orquesta la generación del ciclo completo.

Implementación procedural (no Team Agno) para tener control fino sobre el
loop de retry con feedback. El coordinator recibe el `agent_run_id` ya
creado por el caller (cron o handler HTTP) y persiste:
- cada `AgentMessage` con system+user+response+métricas tras cada `Agent.arun()`
- cada `ContentPiece` con commit propio al cerrar su loop (partial-write seguro)
- el agregado de tokens/costo al cerrar el run.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.agents.content.copy_generator import run_copy_generator
from app.agents.content.grid_planner import run_grid_planner
from app.core.logging import get_logger
from app.db.models.content_cycle import ContentCycle
from app.db.repositories import (
    agent_message_repo,
    agent_run_repo,
    client_repo,
    content_piece_repo,
)
from app.knowledge.brand_vault_parser import BrandRules, parse_brand_vault_file
from app.schemas.agent_trace import AgentTrace
from app.schemas.content_piece import ContentPiece, CycleOutput
from app.validators.brand_compliance import validate_brand_compliance
from app.validators.format_validator import validate_format
from app.validators.naming_parser import build as build_naming
from app.validators.rules_hash import compute_rules_hash

logger = get_logger(__name__)

MAX_RETRIES_PER_PIECE = 2


def _hash(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _load_brand_rules(client_slug: str) -> BrandRules:
    from pathlib import Path

    path = Path(f"brand_vaults/{client_slug}.md")
    if path.exists():
        vault = parse_brand_vault_file(path, client_slug)
        return vault.rules
    return BrandRules()


def _attach_naming(piece: ContentPiece, client_slug: str) -> ContentPiece:
    pillar = str(piece.pillar)
    title = build_naming(piece.date, client_slug, pillar, piece.format)
    return piece.model_copy(update={"title": title})


def _validate_piece(
    piece: ContentPiece, brand_rules: BrandRules, client_slug: str
) -> list[str]:
    brand_result = validate_brand_compliance(piece, brand_rules)
    format_result = validate_format(piece, client_slug=client_slug)
    return brand_result.violations + format_result.violations


def _persist_trace(db: Session, agent_run_id: int, trace: AgentTrace) -> None:
    agent_message_repo.append(
        db,
        agent_run_id=agent_run_id,
        agent_name=trace.agent_name,
        role="output",
        content=trace.to_message_content(),
        tokens_in=trace.tokens_in,
        tokens_out=trace.tokens_out,
        cost_usd=trace.cost_usd,
    )


async def _generate_with_retries(
    db: Session,
    agent_run_id: int,
    piece_skeleton: ContentPiece,
    client_slug: str,
    brand_rules: BrandRules,
) -> tuple[ContentPiece, list[str]]:
    """Devuelve (pieza_final, violaciones_residuales).

    Persiste un AgentMessage por cada llamada al copy_generator (incluyendo retries).
    Si quedan violaciones después de los retries, la pieza requiere revisión manual.
    """
    feedback: list[str] = []
    current = piece_skeleton
    for attempt in range(MAX_RETRIES_PER_PIECE + 1):
        generated, trace = await run_copy_generator(
            current,
            client_slug=client_slug,
            feedback_from_validators=feedback if attempt > 0 else None,
        )
        _persist_trace(db, agent_run_id, trace)
        named = _attach_naming(generated, client_slug)
        violations = _validate_piece(named, brand_rules, client_slug)
        if not violations:
            return named, []
        feedback = violations
        current = named
        logger.info(
            "copy_retry",
            client=client_slug,
            attempt=attempt + 1,
            violations=violations[:3],
        )
    return current, feedback


async def run_strategy_coordinator(
    db: Session,
    client_id: int,
    *,
    agent_run_id: int,
    cycle_start: date | None = None,
    cycle_end: date | None = None,
    weekly_trends: list[dict[str, Any]] | None = None,
    commercial_dates: list[dict[str, Any]] | None = None,
) -> CycleOutput:
    """Genera el cycle completo. El `agent_run` ya debe estar creado por el caller.

    Persiste cada `ContentPiece` en su propia transacción (partial-write seguro)
    y agrega tokens/costo al cerrar el run vía `agent_messages` aggregate.
    """
    client = client_repo.get_by_id(db, client_id)
    if client is None:
        raise ValueError(f"Client {client_id} no existe")

    today = date.today()
    cycle_start = cycle_start or today
    cycle_end = cycle_end or (cycle_start + timedelta(days=14))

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

    try:
        skeleton, _issues, planner_trace = await run_grid_planner(
            client_slug=client.slug,
            cycle_start=cycle_start,
            cycle_end=cycle_end,
            active_platforms=list(client.active_platforms),
            pillar_distribution=dict(client.pillars),
            okrs=okrs_payload,
            commercial_dates=commercial_dates or [],
            weekly_trends=weekly_trends or [],
        )
        _persist_trace(db, agent_run_id, planner_trace)

        brand_rules = _load_brand_rules(client.slug)

        completed: list[ContentPiece] = []
        manual_review: list[ContentPiece] = []
        for piece_skeleton in skeleton:
            final, residual = await _generate_with_retries(
                db,
                agent_run_id,
                piece_skeleton,
                client_slug=client.slug,
                brand_rules=brand_rules,
            )
            piece_status = "requiere_revision_manual" if residual else "borrador_ia"
            piece_rules_hash = compute_rules_hash(brand_rules, str(final.platform))
            content_piece_repo.create(
                db,
                cycle_id=cycle.id,
                date=final.date,
                platform=str(final.platform),
                pillar=str(final.pillar),
                format=str(final.format),
                theme=final.theme,
                title=final.title,
                copy=final.copy,
                cta=final.cta,
                hashtags=list(final.hashtags),
                design_notes=final.design_notes,
                status=piece_status,
                violations=residual,
                validators_rules_hash=piece_rules_hash,
            )
            logger.info(
                "piece_persisted",
                cycle_id=cycle.id,
                status=piece_status,
                violations_count=len(residual),
            )
            if residual:
                manual_review.append(final)
            else:
                completed.append(final)

        cycle.status = "draft"
        db.commit()

        output = CycleOutput(
            cycle_id=cycle.id,
            pieces=completed,
            requires_manual_review=manual_review,
        )
        metrics = agent_message_repo.aggregate_metrics_by_run(db, agent_run_id)
        tokens_used = int(metrics["tokens_used"]) if metrics["tokens_used"] else None
        cost_usd = float(metrics["cost_usd"]) if metrics["cost_usd"] else None
        if not tokens_used:
            logger.warning(
                "agent_run_zero_tokens",
                agent_run_id=agent_run_id,
                cycle_id=cycle.id,
            )
        agent_run_repo.mark_finished(
            db,
            agent_run_id,
            output_hash=_hash(output.model_dump(mode="json")),
            tokens_used=tokens_used,
            cost_usd=cost_usd,
        )
        logger.info(
            "cycle_generated",
            cycle_id=cycle.id,
            pieces=len(completed),
            manual_review=len(manual_review),
            tokens_used=tokens_used,
            cost_usd=cost_usd,
        )
        return output
    except Exception as exc:
        agent_run_repo.mark_failed(db, agent_run_id, str(exc))
        raise
