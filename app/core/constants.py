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

NAMING_CONVENTION_REGEX = r"^\d{8}_[A-Z0-9]+_[A-Z]+_[A-Z]+$"
