"""Calendarizer: ideas + format_mix → grilla calendarizada (skeletons de ContentPiece).

Reemplaza al ex Grid Planner. La diferencia con el predecesor es que recibe
ideas pre-generadas (por el Ideator) en vez de partir de cero.
"""

from __future__ import annotations

from collections import Counter
from datetime import date

from agno.agent import Agent
from pydantic import BaseModel, Field

from app.agents.base import base_agent_kwargs
from app.core.constants import Provider
from app.core.prompts import load_prompt
from app.schemas.content_piece import ContentPiece


class CalendarizerOutput(BaseModel):
    # `min_length=0` para tolerar planes mensuales muy chicos cuya conversión
    # a la matriz quincenal redondea todo a 0 en una de las dos mitades del
    # mes (caso `monthly=1` en la 2da quincena).
    pieces: list[ContentPiece] = Field(min_length=0, max_length=100)


def build_calendarizer(
    *, api_key: str, model_override: str, provider: Provider
) -> Agent:
    return Agent(
        **base_agent_kwargs(
            agent_name="calendarizer",
            description=(
                "Calendarizador: asigna ideas a fechas + plataformas + formatos "
                "respetando exactamente la matriz `format_mix` del plan."
            ),
            instructions=load_prompt("content/calendarizer.md"),
            api_key=api_key,
            model_override=model_override,
            provider=provider,
            output_schema=CalendarizerOutput,
        ),
    )


def validate_format_distribution(
    pieces: list[ContentPiece],
    target: dict[str, dict[str, int]],
) -> list[str]:
    """Verifica que la matriz `{platform: {format: count}}` real coincida con el target del plan."""
    if not pieces:
        return ["Grilla vacía"]
    actual: Counter[tuple[str, str]] = Counter(
        (str(p.platform), str(p.format)) for p in pieces
    )
    violations: list[str] = []
    expected_pairs = {
        (platform, fmt) for platform, formats in target.items() for fmt in formats
    }
    for platform, formats in target.items():
        for fmt, expected in formats.items():
            observed = actual.get((platform, fmt), 0)
            if observed != expected:
                violations.append(
                    f"{platform}/{fmt}: target {expected}, observado {observed}"
                )
    extras = [pair for pair in actual if pair not in expected_pairs]
    for platform, fmt in extras:
        violations.append(
            f"{platform}/{fmt}: pieza generada fuera del plan (count {actual[(platform, fmt)]})"
        )
    return violations


def validate_dates_in_range(
    pieces: list[ContentPiece], start: date, end: date
) -> list[str]:
    return [
        f"Pieza {p.theme}: fecha {p.date} fuera del ciclo [{start}, {end}]"
        for p in pieces
        if p.date < start or p.date > end
    ]
