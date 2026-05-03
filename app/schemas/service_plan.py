"""Schemas Pydantic para ServicePlan.

`format_mix` es una matriz **MENSUAL** `{platform: {format: monthly_count}}`
validada contra los literales `Platform` y `ContentFormat`. El ciclo de
generación es quincenal, así que `monthly_to_biweekly_format_mix` reparte
los counts entre las dos quincenas del mes con una regla determinista:

- `cycle_start.day <= 15` → primera quincena → `ceil(monthly / 2)`.
- `cycle_start.day >= 16` → segunda quincena → `floor(monthly / 2)`.

Esto garantiza que la suma de las dos quincenas = total mensual (un
`monthly=3` se reparte 2+1, `monthly=4` se reparte 2+2, `monthly=1` cae
todo en la primera quincena).

`pieces_per_month_of` totaliza la matriz mensual (display en UI/listados).
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.types import ContentFormat, Platform

VALID_PLATFORMS: frozenset[str] = frozenset(get_args(Platform))
VALID_FORMATS: frozenset[str] = frozenset(get_args(ContentFormat))

SLUG_PATTERN = r"^[a-z0-9][a-z0-9-]{0,49}$"


def _validate_format_mix(value: dict[str, dict[str, int]]) -> dict[str, dict[str, int]]:
    if not value:
        raise ValueError("format_mix no puede estar vacío")
    cleaned: dict[str, dict[str, int]] = {}
    for platform, formats in value.items():
        if platform not in VALID_PLATFORMS:
            raise ValueError(
                f"plataforma '{platform}' inválida; permitidas: {sorted(VALID_PLATFORMS)}"
            )
        if not isinstance(formats, dict) or not formats:
            raise ValueError(
                f"format_mix['{platform}'] debe ser un dict no vacío de formato → count"
            )
        platform_clean: dict[str, int] = {}
        for fmt, count in formats.items():
            if fmt not in VALID_FORMATS:
                raise ValueError(
                    f"formato '{fmt}' inválido en '{platform}'; permitidos: "
                    f"{sorted(VALID_FORMATS)}"
                )
            if not isinstance(count, int) or count <= 0:
                raise ValueError(
                    f"format_mix['{platform}']['{fmt}'] debe ser entero > 0 (recibido: {count})"
                )
            platform_clean[fmt] = count
        cleaned[platform] = platform_clean
    return cleaned


class ServicePlanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    name: str
    format_mix: dict[str, dict[str, int]]
    includes_copy: bool
    is_active: bool
    created_at: datetime

    @property
    def pieces_per_month(self) -> int:
        return sum(c for formats in self.format_mix.values() for c in formats.values())

    @property
    def platforms(self) -> list[str]:
        return sorted(self.format_mix.keys())


class ServicePlanCreate(BaseModel):
    slug: str = Field(min_length=1, max_length=50, pattern=SLUG_PATTERN)
    name: str = Field(min_length=1, max_length=200)
    format_mix: dict[str, dict[str, int]] = Field(default_factory=dict)
    includes_copy: bool = True
    is_active: bool = True

    @field_validator("format_mix")
    @classmethod
    def _check_format_mix(
        cls, value: dict[str, dict[str, int]]
    ) -> dict[str, dict[str, int]]:
        return _validate_format_mix(value)


class ServicePlanUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    format_mix: dict[str, dict[str, int]] = Field(default_factory=dict)
    includes_copy: bool = True
    is_active: bool = True

    @field_validator("format_mix")
    @classmethod
    def _check_format_mix(
        cls, value: dict[str, dict[str, int]]
    ) -> dict[str, dict[str, int]]:
        return _validate_format_mix(value)


def pieces_per_month_of(format_mix: dict[str, dict[str, int]]) -> int:
    """Total de piezas mensuales del plan (suma de la matriz tal cual)."""
    return sum(c for formats in format_mix.values() for c in formats.values())


def platforms_of(format_mix: dict[str, dict[str, int]]) -> list[str]:
    return sorted(format_mix.keys())


def monthly_to_biweekly_format_mix(
    monthly_mix: dict[str, dict[str, int]],
    cycle_start: date,
) -> dict[str, dict[str, int]]:
    """Reparte una matriz MENSUAL en una matriz QUINCENAL determinista.

    Días 1-15 (1ra quincena del mes) usan `ceil(monthly / 2)`, días 16-31
    usan `floor(monthly / 2)`. Suma de ambas quincenas == total mensual.

    Si un `(platform, format)` resulta en 0 piezas para esta quincena (caso
    de un `monthly=1` en la 2da quincena), se omite del dict resultante —
    el calendarizador no recibe esa key.
    """
    is_first_half = cycle_start.day <= 15
    rounder = math.ceil if is_first_half else math.floor
    out: dict[str, dict[str, int]] = {}
    for platform, formats in monthly_mix.items():
        platform_out: dict[str, int] = {}
        for fmt, monthly_count in formats.items():
            biweekly = int(rounder(monthly_count / 2))
            if biweekly > 0:
                platform_out[fmt] = biweekly
        if platform_out:
            out[platform] = platform_out
    return out


def pieces_per_cycle_of(
    monthly_mix: dict[str, dict[str, int]], cycle_start: date
) -> int:
    """Total de piezas que se van a generar en este ciclo quincenal."""
    biweekly = monthly_to_biweekly_format_mix(monthly_mix, cycle_start)
    return sum(c for formats in biweekly.values() for c in formats.values())
