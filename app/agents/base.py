"""Factory base para agentes Agno con configuración runtime resuelta.

Snapshot semantics: la resolución de `(api_key, model_id, provider)` ocurre
**una vez por agente** al entry del coordinator (no en cada construcción de
agente, no compartida entre agentes). Los kwargs `api_key`, `model_override`
y `provider` son **requeridos** en `model_for()` y `base_agent_kwargs()` —
sin default-None — para que mypy capture call sites que olviden propagar el
snapshot.

Multi-provider: `model_for()` despacha entre `Claude`, `OpenAIChat` y
`OpenRouter` según el `provider` resuelto. El env override `AGENT_MODEL_*`
acepta `provider:model` (ej. `openai:gpt-4o`); valor sin prefijo se interpreta
como Anthropic por compat con overrides existentes.
"""

from __future__ import annotations

import os
from typing import Any

from agno.agent import Agent
from agno.models.anthropic import Claude
from agno.models.openai import OpenAIChat
from agno.models.openrouter import OpenRouter
from sqlalchemy.orm import Session

from app.config import settings
from app.core.constants import (
    DEFAULT_MODEL,
    PROVIDERS,
    Provider,
    provider_for_model,
)
from app.db.repositories import app_settings_repo

AgnoModel = Claude | OpenAIChat | OpenRouter


def _parse_env_override(value: str) -> tuple[Provider, str]:
    """Parse `AGENT_MODEL_*` env value: `provider:model` o solo `model` (compat).

    `value` ya viene strip()-eado por el caller. Si tiene prefijo `provider:`
    válido, retorna ese provider + el resto como model_id. Si no tiene prefijo
    (o el prefijo no es un provider conocido), se asume Anthropic — eso preserva
    los overrides pre-multi-provider tipo `AGENT_MODEL_X=claude-sonnet-4-6`.
    """
    if ":" in value:
        prefix, _, rest = value.partition(":")
        if prefix in PROVIDERS:
            return prefix, rest
    return "anthropic", value


def _api_key_for(db: Session, provider: Provider) -> str:
    """Resuelve la api_key del provider con la asimetría documentada:

    - Row con `value=""` (explicit clear) → respeta y NO cae al env.
    - Row ausente (None) → cae al env.
    - Sin env → string vacío (Agno SDK levanta auth error en arun()).
    """
    sqlite_key = app_settings_repo.get(db, f"{provider}_api_key")
    if sqlite_key is not None:
        return sqlite_key
    env_value = {
        "anthropic": settings.ANTHROPIC_API_KEY,
        "openai": settings.OPENAI_API_KEY,
        "openrouter": settings.OPENROUTER_API_KEY,
    }[provider]
    return env_value or ""


def resolve_runtime_settings(
    db: Session, agent_name: str
) -> tuple[str, str, Provider]:
    """Resuelve `(api_key, model_id, provider)` aplicando precedencia:

    Para `(provider, model_id)`:
      1. env `AGENT_MODEL_{AGENT_NAME}` parseado como `provider:model` (con compat
         para valor sin prefijo → Anthropic). No UI-editable.
      2. SQLite (`default_provider`, `default_model`). UI-editable. Empty-string
         en cualquiera cae al fallback (un valor "" no tiene semántica).
      3. env (`DEFAULT_MODEL` env var) → provider derivado vía
         `provider_for_model()`; si el modelo no está en el catálogo, se asume
         Anthropic (operador puso un ID válido fuera del catálogo).
      4. constante `DEFAULT_MODEL` + provider derivado vía `provider_for_model()`.

    Para `api_key`: lookup de `{provider}_api_key` en SQLite con la asimetría
    documentada (`""` = explicit clear, no fallback al env).

    El llamador debe invocar esto **una vez por agente** al entry del coordinator
    y pasar la tupla resuelta al builder de ese agente. Cambios en `app_settings`
    durante el run no afectan al run en curso.
    """
    # --- (provider, model_id) ---
    env_override = os.getenv(f"AGENT_MODEL_{agent_name.upper()}")
    if env_override:
        provider, model_id = _parse_env_override(env_override)
    else:
        sqlite_provider_raw = app_settings_repo.get(db, "default_provider")
        sqlite_model = app_settings_repo.get(db, "default_model")
        if sqlite_provider_raw in PROVIDERS and sqlite_model:
            provider = sqlite_provider_raw  # type: ignore[assignment]
            model_id = sqlite_model
        else:
            env_default_model = os.getenv("DEFAULT_MODEL") or DEFAULT_MODEL
            model_id = env_default_model
            provider = provider_for_model(model_id) or "anthropic"

    # --- api_key del provider activo ---
    api_key = _api_key_for(db, provider)

    return api_key, model_id, provider


def model_for(
    agent_name: str,
    *,
    api_key: str,
    model_override: str,
    provider: Provider,
) -> AgnoModel:
    """Construye el modelo Agno con snapshot ya resuelto, despachando por provider.

    Kwargs requeridos a propósito (sin default-None) — olvidar pasar uno
    rompe mypy en el call site, no en runtime con auth error opaco.

    `agent_name` se mantiene como positional por compatibilidad con la signature
    original; hoy no influye en la construcción (el override por agente se aplica
    en `resolve_runtime_settings`).

    Cuando `api_key` es vacío, dejamos que Agno levante de su propio fallback
    (env var del SDK del provider). Si tampoco hay key en el env, el SDK lanza
    auth error en arun().
    """
    del agent_name  # nombrado para la signature pero ya resuelto upstream
    if provider == "anthropic":
        return Claude(id=model_override, api_key=api_key) if api_key else Claude(id=model_override)
    if provider == "openai":
        return (
            OpenAIChat(id=model_override, api_key=api_key)
            if api_key
            else OpenAIChat(id=model_override)
        )
    if provider == "openrouter":
        return (
            OpenRouter(id=model_override, api_key=api_key)
            if api_key
            else OpenRouter(id=model_override)
        )
    # Defensa: PROVIDERS Literal asegura que mypy detecte cobertura faltante,
    # pero a runtime un value inesperado debería fallar fuerte (no fallback
    # silencioso a Anthropic).
    raise ValueError(f"provider desconocido: {provider!r}")


def session_id_for(agent_name: str, client_slug: str, *parts: str) -> str:
    suffix = "_".join(parts) if parts else ""
    base = f"{agent_name}_{client_slug}"
    return f"{base}_{suffix}" if suffix else base


def base_agent_kwargs(
    agent_name: str,
    description: str,
    instructions: str,
    *,
    api_key: str,
    model_override: str,
    provider: Provider,
    output_schema: type[Any] | None = None,
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "name": agent_name,
        "model": model_for(
            agent_name,
            api_key=api_key,
            model_override=model_override,
            provider=provider,
        ),
        "description": description,
        "instructions": instructions,
    }
    if output_schema is not None:
        kwargs["output_schema"] = output_schema
    return kwargs


__all__ = [
    "Agent",
    "AgnoModel",
    "base_agent_kwargs",
    "model_for",
    "resolve_runtime_settings",
    "session_id_for",
]
