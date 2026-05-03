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
        # Pagos (provee acceso a modelos de los grandes con un solo billing)
        {"id": "anthropic/claude-3.5-sonnet", "display_name": "Claude 3.5 Sonnet (via OpenRouter)"},
        {"id": "openai/gpt-4o", "display_name": "GPT-4o (via OpenRouter)"},
        {"id": "openai/gpt-4o-mini", "display_name": "GPT-4o mini (via OpenRouter)"},
        {
            "id": "meta-llama/llama-3.3-70b-instruct",
            "display_name": "Llama 3.3 70B Instruct (via OpenRouter)",
        },
        {
            "id": "google/gemini-2.0-flash-exp",
            "display_name": "Gemini 2.0 Flash (via OpenRouter)",
        },
        # Free tier — ranked por popularidad/votos en OpenRouter (May 2026).
        # Atención: no todos los free models soportan structured output (Pydantic
        # output_schema); si el run falla con error de schema, el operador puede
        # cambiar el modelo desde /settings sin tocar código.
        {
            "id": "tencent/hy3-preview:free",
            "display_name": "Hy3 Preview — free (Tencent, #1 OpenRouter)",
        },
        {
            "id": "openai/gpt-oss-120b:free",
            "display_name": "GPT-OSS 120B — free (OpenAI open weights)",
        },
        {
            "id": "openai/gpt-oss-20b:free",
            "display_name": "GPT-OSS 20B — free (OpenAI open weights)",
        },
        {
            "id": "qwen/qwen3-coder:free",
            "display_name": "Qwen3 Coder — free (top free coding model)",
        },
        {
            "id": "z-ai/glm-4.5-air:free",
            "display_name": "GLM 4.5 Air — free (Z.ai)",
        },
        {
            "id": "meta-llama/llama-3.3-70b-instruct:free",
            "display_name": "Llama 3.3 70B Instruct — free (Meta)",
        },
        {
            "id": "google/gemma-4-26b-a4b-it:free",
            "display_name": "Gemma 4 26B (a4b) IT — free (Google)",
        },
        {
            "id": "google/gemma-4-31b-it:free",
            "display_name": "Gemma 4 31B IT — free (Google)",
        },
        {
            "id": "nvidia/nemotron-3-super-120b-a12b:free",
            "display_name": "Nemotron 3 Super 120B — free (Nvidia)",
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
