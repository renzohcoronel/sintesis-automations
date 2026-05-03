"""Constantes globales: límites de plataforma, defaults."""

from __future__ import annotations

from typing import TypedDict


class PlatformLimits(TypedDict):
    copy_max: int
    hashtags_max: int


PLATFORM_LIMITS: dict[str, PlatformLimits] = {
    "instagram": {"copy_max": 2200, "hashtags_max": 30},
    "facebook": {"copy_max": 63206, "hashtags_max": 100},
    "linkedin": {"copy_max": 3000, "hashtags_max": 5},
    "tiktok": {"copy_max": 2200, "hashtags_max": 8},
    "x": {"copy_max": 280, "hashtags_max": 3},
    "youtube": {"copy_max": 5000, "hashtags_max": 15},
}

DEFAULT_MODEL = "claude-opus-4-7"

# Modelos que la UI ofrece en el dropdown de /settings. Mantener alineado con
# los IDs reales de Anthropic — Agno los pasa tal cual al SDK.
SUPPORTED_MODELS: list[str] = [
    "claude-opus-4-7",
    "claude-sonnet-4-6",
    "claude-haiku-4-5-20251001",
]

# Pillar token admite letras, dígitos y dashes — los pillars son free-text y
# `naming_parser.build` sanitiza espacios/símbolos a dashes.
NAMING_CONVENTION_REGEX = r"^\d{8}_[A-Z0-9]+_[A-Z0-9-]+_[A-Z]+$"
