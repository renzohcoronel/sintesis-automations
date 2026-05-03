"""Constantes globales: límites de plataforma, defaults, catálogo de modelos LLM."""

from __future__ import annotations

from typing import Literal, TypedDict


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

# --- Catálogo de modelos LLM (multi-provider) ---
# El operador elige provider + modelo desde /settings; la key del provider activo
# se persiste en `app_settings`. Mantener la lista al día — los IDs van tal cual
# al SDK de Agno (Claude / OpenAIChat / OpenRouter).

Provider = Literal["anthropic", "openai", "openrouter"]

PROVIDERS: tuple[Provider, ...] = ("anthropic", "openai", "openrouter")

# Display label canónico por provider. Usado por la UI (/settings, dashboard)
# y mensajes de error. Sumar un provider obliga a actualizar este dict en el
# mismo lugar que `PROVIDERS` y `MODEL_CATALOG`.
PROVIDER_LABELS: dict[Provider, str] = {
    "anthropic": "Anthropic",
    "openai": "OpenAI",
    "openrouter": "OpenRouter",
}


class ModelEntry(TypedDict):
    id: str
    display_name: str


MODEL_CATALOG: dict[Provider, list[ModelEntry]] = {
    "anthropic": [
        {"id": "claude-opus-4-7", "display_name": "Claude Opus 4.7"},
        {"id": "claude-sonnet-4-6", "display_name": "Claude Sonnet 4.6"},
        {"id": "claude-haiku-4-5-20251001", "display_name": "Claude Haiku 4.5"},
    ],
    "openai": [
        {"id": "gpt-4o", "display_name": "GPT-4o"},
        {"id": "gpt-4o-mini", "display_name": "GPT-4o mini"},
        {"id": "o3-mini", "display_name": "o3-mini"},
    ],
    "openrouter": [
        # Solo modelos con structured output confiable. El pipeline depende de
        # que cada agente devuelva un Pydantic schema parseable; modelos sin
        # JSON-schema nativo (Llama, Gemma, GLM, Qwen, GPT-OSS, Nemotron, Hy3)
        # quemados en runs previos: el LLM emitía prosa o JSON truncado y el
        # workflow moría en el primer agente. Mantener acá solo los que el
        # backend respeta `response_format` / tool calling con fidelidad.
        {"id": "anthropic/claude-3.5-sonnet", "display_name": "Claude 3.5 Sonnet (via OpenRouter)"},
        {"id": "openai/gpt-4o", "display_name": "GPT-4o (via OpenRouter)"},
        {"id": "openai/gpt-4o-mini", "display_name": "GPT-4o mini (via OpenRouter)"},
        {
            "id": "google/gemini-2.0-flash-exp",
            "display_name": "Gemini 2.0 Flash (via OpenRouter)",
        },
    ],
}

DEFAULT_MODEL = "claude-opus-4-7"


def provider_for_model(model_id: str) -> Provider | None:
    """Busca `model_id` en el catálogo y retorna su provider (o None si no existe).

    Permite derivar el provider del fallback final (`DEFAULT_MODEL`) y validar
    que un `default_model` guardado en SQLite pertenezca al `default_provider`
    elegido (cross-validation R11).
    """
    for provider, entries in MODEL_CATALOG.items():
        for entry in entries:
            if entry["id"] == model_id:
                return provider
    return None

# Pillar token admite letras, dígitos y dashes — los pillars son free-text y
# `naming_parser.build` sanitiza espacios/símbolos a dashes.
NAMING_CONVENTION_REGEX = r"^\d{8}_[A-Z0-9]+_[A-Z0-9-]+_[A-Z]+$"


# --- Paginación de listados en la UI administrativa ---
# Cada handler declara su `per_page` por defecto y el operador puede cambiarlo
# con el selector del pager. `ALLOWED_PER_PAGE` acota lo que el selector
# expone (y lo que `Paginator` acepta sin clampear) — fuera de esa lista el
# valor se descarta y se vuelve al default del handler.
DEFAULT_PER_PAGE = 25
MAX_PER_PAGE = 100
ALLOWED_PER_PAGE: tuple[int, ...] = (10, 20, 25, 50, 100)
