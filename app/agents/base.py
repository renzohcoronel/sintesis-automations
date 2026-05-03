"""Factory base para agentes Agno con configuración runtime resuelta.

Snapshot semantics: la resolución de `(api_key, model_id, provider)` ocurre
**una vez por agente** al entry del coordinator (no en cada construcción de
agente, no compartida entre agentes). Los kwargs `api_key`, `model_override`
y `provider` son **requeridos** en `model_for()` y `base_agent_kwargs()` —
sin default-None — para que mypy capture call sites que olviden propagar el
snapshot.

Source-of-truth para credenciales: SQLite `app_settings` exclusivamente. **No
hay fallback al env**: si la row del provider activo no existe o está vacía,
`model_for()` levanta `ConfigurationError` antes de construir el modelo. Eso
impide el fallback implícito que hace el SDK de Agno (`api_key or getenv(...)`)
y le da al operador un error claro: "configurá la key desde /settings".

Multi-provider: `model_for()` despacha entre `Claude`, `OpenAIChat` y
`OpenRouter` según el `provider` resuelto. El env override `AGENT_MODEL_*`
acepta `provider:model` (ej. `openai:gpt-4o`); valor sin prefijo se interpreta
como Anthropic por compat con overrides existentes. Esto NO es fallback al
env — es un mecanismo de override deliberado per-agent que toma precedencia
sobre la SQLite.
"""

from __future__ import annotations

import os
from typing import Any

from agno.agent import Agent
from agno.models.anthropic import Claude
from agno.models.openai import OpenAIChat
from agno.models.openrouter import OpenRouter
from sqlalchemy.orm import Session

from app.core.constants import (
    DEFAULT_MODEL,
    PROVIDERS,
    Provider,
    provider_for_model,
)
from app.core.exceptions import ConfigurationError
from app.db.repositories import app_settings_repo

AgnoModel = Claude | OpenAIChat | OpenRouter


def _parse_env_override(value: str) -> tuple[Provider, str]:
    """Parse `AGENT_MODEL_*` env value: `provider:model` o solo `model` (compat).

    Si tiene prefijo `provider:` válido y model no-vacío, retorna esa tupla.
    Si no tiene prefijo (o el prefijo no es un provider conocido), se asume
    Anthropic — preserva los overrides pre-multi-provider tipo
    `AGENT_MODEL_X=claude-sonnet-4-6`.
    """
    value = value.strip()
    if ":" in value:
        prefix, _, rest = value.partition(":")
        if prefix in PROVIDERS and rest:
            return prefix, rest
    return "anthropic", value


def _api_key_for(db: Session, provider: Provider) -> str:
    """Resuelve la api_key del provider — solo SQLite, sin fallback al env.

    Retorna el string almacenado en `app_settings.{provider}_api_key`. Si la
    row no existe o tiene `value=""`, retorna `""`. El caller (`model_for`)
    decide qué hacer con la string vacía (levantar ConfigurationError).
    """
    sqlite_key = app_settings_repo.get(db, f"{provider}_api_key")
    return sqlite_key or ""


def resolve_runtime_settings(
    db: Session, agent_name: str
) -> tuple[str, str, Provider]:
    """Resuelve `(api_key, model_id, provider)` aplicando precedencia:

    Para `(provider, model_id)`:
      1. env `AGENT_MODEL_{AGENT_NAME}` parseado como `provider:model` (con compat
         para valor sin prefijo → Anthropic). Override deliberado per-agent.
      2. SQLite (`default_provider`, `default_model`). UI-editable. Empty-string
         en cualquiera cae al fallback (un valor "" no tiene semántica).
      3. constante `DEFAULT_MODEL` + provider derivado vía `provider_for_model()`.

    Para `api_key`: lookup de `{provider}_api_key` en SQLite. Sin fallback al
    env. Si la row es None o "", retorna "" — `model_for` levanta
    ConfigurationError al intentar construir el modelo.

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
            model_id = DEFAULT_MODEL
            provider = provider_for_model(model_id) or "anthropic"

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

    Si `api_key` es vacío levanta `ConfigurationError`. Esto evita que el SDK
    de Agno haga su propio fallback al env (`self.api_key or getenv(...)`),
    cerrando un canal silencioso de leak de credenciales del shell.
    """
    del agent_name  # nombrado para la signature pero ya resuelto upstream
    if not api_key:
        raise ConfigurationError(
            f"API key de {provider} no configurada en SQLite — "
            f"andá a /settings y guardala."
        )
    if provider == "anthropic":
        return Claude(id=model_override, api_key=api_key)
    if provider == "openai":
        return OpenAIChat(id=model_override, api_key=api_key)
    if provider == "openrouter":
        return OpenRouter(id=model_override, api_key=api_key)
    # Defensa: PROVIDERS Literal asegura que mypy detecte cobertura faltante,
    # pero a runtime un value inesperado debería fallar fuerte.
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
