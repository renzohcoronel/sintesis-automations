"""Strategy Coordinator: orquesta la generación del ciclo completo.

Implementación procedural (no Team Agno) para tener control fino sobre el
loop de retry con feedback. El método queda fácil de envolver como Team
si el día de mañana se quiere streaming/tracing por sub-agente desde AgentOS.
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
from app.db.repositories import agent_run_repo, client_repo
from app.knowledge.brand_vault_parser import BrandRules, parse_brand_vault_file
from app.schemas.content_piece import ContentPiece, CycleOutput
from app.validators.brand_compliance import validate_brand_compliance
from app.validators.format_validator import validate_format
from app.validators.naming_parser import build as build_naming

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


async def _generate_with_retries(
    piece_skeleton: ContentPiece,
    client_slug: str,
    brand_rules: BrandRules,
) -> tuple[ContentPiece, list[str]]:
    """Devuelve (pieza_final, violaciones_residuales).

    Si quedan violaciones después de los retries, la pieza requiere revisión manual.
    """
    feedback: list[str] = []
    current = piece_skeleton
    for attempt in range(MAX_RETRIES_PER_PIECE + 1):
        generated = await run_copy_generator(
            current,
            client_slug=client_slug,
            feedback_from_validators=feedback if attempt > 0 else None,
        )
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
    cycle_start: date | None = None,
    cycle_end: date | None = None,
    weekly_trends: list[dict[str, Any]] | None = None,
    commercial_dates: list[dict[str, Any]] | None = None,
) -> CycleOutput:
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

    input_payload = {
        "client_slug": client.slug,
        "cycle_start": cycle_start.isoformat(),
        "cycle_end": cycle_end.isoformat(),
        "active_platforms": client.active_platforms,
        "pillar_distribution": client.pillars,
        "okrs": okrs_payload,
        "commercial_dates": commercial_dates or [],
        "weekly_trends": weekly_trends or [],
    }
    run = agent_run_repo.create(
        db,
        agent_name="strategy_coordinator",
        input_hash=_hash(input_payload),
        client_id=client_id,
        metadata={"cycle_id": cycle.id},
    )

    try:
        skeleton, _issues = await run_grid_planner(
            client_slug=client.slug,
            cycle_start=cycle_start,
            cycle_end=cycle_end,
            active_platforms=list(client.active_platforms),
            pillar_distribution=dict(client.pillars),
            okrs=okrs_payload,
            commercial_dates=commercial_dates or [],
            weekly_trends=weekly_trends or [],
        )

        brand_rules = _load_brand_rules(client.slug)

        completed: list[ContentPiece] = []
        manual_review: list[ContentPiece] = []
        for piece_skeleton in skeleton:
            final, residual = await _generate_with_retries(
                piece_skeleton,
                client_slug=client.slug,
                brand_rules=brand_rules,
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
        agent_run_repo.mark_finished(
            db,
            run.id,
            output_hash=_hash(output.model_dump(mode="json")),
        )
        logger.info(
            "cycle_generated",
            cycle_id=cycle.id,
            pieces=len(completed),
            manual_review=len(manual_review),
        )
        return output
    except Exception as exc:
        agent_run_repo.mark_failed(db, run.id, str(exc))
        raise
