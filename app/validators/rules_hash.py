"""Hash de reglas activas usadas durante la validación de una pieza.

Permite detectar drift entre el momento en que se generó/aprobó una pieza y el
estado actual de las reglas. Si el hash de la pieza difiere del actual, una pieza
con override puede tener violaciones nuevas u obsoletas.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict

from app.core.constants import NAMING_CONVENTION_REGEX, PLATFORM_LIMITS
from app.knowledge.brand_vault_parser import BrandRules


def compute_rules_hash(brand_rules: BrandRules, platform: str) -> str:
    """sha256 determinístico de las reglas que aplican a una pieza dada.

    Cubre brand rules + límites de la plataforma de la pieza + naming regex.
    Cualquier cambio en estos invalida overrides previos.
    """
    payload = {
        "brand_rules": asdict(brand_rules),
        "platform_limits": PLATFORM_LIMITS.get(platform),
        "naming_regex": NAMING_CONVENTION_REGEX,
    }
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()
