"""Grid Planner: define el esqueleto de 15-30 piezas para el ciclo."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date
from typing import Any

from agno.agent import Agent
from pydantic import BaseModel, Field

from app.agents.base import base_agent_kwargs
from app.core.logging import get_logger
from app.core.prompts import load_prompt
from app.schemas.content_piece import ContentPiece

logger = get_logger(__name__)


class GridPlannerOutput(BaseModel):
    pieces: list[ContentPiece] = Field(min_length=10, max_length=40)


def build_grid_planner() -> Agent:
    return Agent(
        **base_agent_kwargs(
            agent_name="grid_planner",
            description="Content Planner que diseña el esqueleto del ciclo.",
            instructions=load_prompt("content/grid_planner.md"),
            output_schema=GridPlannerOutput,
        ),
    )


def validate_pillar_distribution(
    pieces: list[ContentPiece],
    target: dict[str, float],
    tolerance: float = 0.10,
) -> list[str]:
    """Verifica que la distribución por pilares respete ±tolerance vs target."""
    if not pieces:
        return ["Grilla vacía"]
    counts = Counter(str(p.pillar) for p in pieces)
    total = sum(counts.values())
    actual = {pillar: count / total for pillar, count in counts.items()}
    violations: list[str] = []
    for pillar, target_pct in target.items():
        observed = actual.get(pillar, 0.0)
        if abs(observed - target_pct) > tolerance:
            violations.append(
                f"Pilar {pillar}: target {target_pct:.0%}, observado {observed:.0%} "
                f"(fuera de ±{tolerance:.0%})"
            )
    return violations


def validate_active_platforms(
    pieces: list[ContentPiece], active: list[str]
) -> list[str]:
    return [
        f"Pieza {p.title or p.theme} en plataforma no activa: {p.platform}"
        for p in pieces
        if p.platform not in active
    ]


def validate_dates_in_range(
    pieces: list[ContentPiece], start: date, end: date
) -> list[str]:
    return [
        f"Pieza {p.theme}: fecha {p.date} fuera del ciclo [{start}, {end}]"
        for p in pieces
        if p.date < start or p.date > end
    ]


async def run_grid_planner(
    client_slug: str,
    cycle_start: date,
    cycle_end: date,
    active_platforms: list[str],
    pillar_distribution: dict[str, float],
    okrs: list[dict[str, Any]],
    commercial_dates: list[dict[str, Any]],
    weekly_trends: list[dict[str, Any]],
) -> tuple[list[ContentPiece], list[str]]:
    payload = {
        "client_slug": client_slug,
        "cycle_start": cycle_start.isoformat(),
        "cycle_end": cycle_end.isoformat(),
        "active_platforms": active_platforms,
        "pillar_distribution": pillar_distribution,
        "okrs": okrs,
        "commercial_dates": commercial_dates,
        "weekly_trends": weekly_trends,
    }
    agent = build_grid_planner()
    response = await agent.arun(
        f"Generá el esqueleto de la grilla a partir de:\n\n"
        f"{json.dumps(payload, ensure_ascii=False, default=str)}"
    )
    content: Any = getattr(response, "content", response)
    if isinstance(content, GridPlannerOutput):
        output = content
    elif isinstance(content, dict):
        output = GridPlannerOutput.model_validate(content)
    else:
        output = GridPlannerOutput.model_validate_json(str(content))

    pieces = output.pieces
    issues = (
        validate_pillar_distribution(pieces, pillar_distribution)
        + validate_active_platforms(pieces, active_platforms)
        + validate_dates_in_range(pieces, cycle_start, cycle_end)
    )
    if issues:
        logger.warning("grid_planner_issues", count=len(issues), issues=issues[:5])
    return pieces, issues
