"""Factory base para agentes Agno con configuración runtime resuelta.

Snapshot semantics: la resolución de `api_key` + `model_id` ocurre al entry del
coordinator (no en cada construcción de agente). Los kwargs `api_key` y
`model_override` son **requeridos** en `model_for()` y `base_agent_kwargs()` —
sin default-None — para que mypy capture call sites que olviden propagar el
snapshot.
"""

from __future__ import annotations

import os
from typing import Any

from agno.agent import Agent
from agno.models.anthropic import Claude
from sqlalchemy.orm import Session

from app.config import settings
from app.core.constants import DEFAULT_MODEL
from app.db.repositories import app_settings_repo


def resolve_runtime_settings(db: Session, agent_name: str) -> tuple[str, str]:
    """Resuelve (api_key, model_id) aplicando precedencia:

    Para `model_id`:
      1. env `AGENT_MODEL_{AGENT_NAME}` (override por agente, no UI-editable)
      2. SQLite `app_settings.default_model` (UI-editable)
      3. env `DEFAULT_MODEL`
      4. `constants.DEFAULT_MODEL`
    Empty-string en SQLite → cae al fallback (un modelo "" no tiene semántica).

    Para `api_key`:
      1. SQLite `app_settings.anthropic_api_key` (UI-editable, **respeta empty
         string como explicit clear**: NO cae al env)
      2. env `ANTHROPIC_API_KEY`
      3. ""

    El llamador debe invocar esto **una sola vez** al entry del coordinator y
    pasar la tupla resuelta al resto de la pila para preservar el snapshot
    (cambios en `app_settings` durante el run no afectan al run en curso).
    """
    # --- model_id --- empty string en SQLite → falsy → cae al env/constant.
    env_override = os.getenv(f"AGENT_MODEL_{agent_name.upper()}")
    sqlite_model = app_settings_repo.get(db, "default_model")
    model_id = (
        env_override or sqlite_model or os.getenv("DEFAULT_MODEL") or DEFAULT_MODEL
    )

    # --- api_key --- distinción `is not None` vs falsy: row con value="" es
    # "explicit clear" (operador deshabilitó la key), respetar y NO caer al env.
    # Solo "no row" (None) cae al env. Asimetría documentada en el plan.
    sqlite_key = app_settings_repo.get(db, "anthropic_api_key")
    api_key = sqlite_key if sqlite_key is not None else (settings.ANTHROPIC_API_KEY or "")

    return api_key, model_id


def model_for(agent_name: str, *, api_key: str, model_override: str) -> Claude:
    """Construye el modelo Claude con snapshot ya resuelto.

    Kwargs requeridos a propósito (sin default-None) — olvidar pasar uno
    rompe mypy en el call site, no en runtime con auth error opaco.

    `agent_name` se mantiene como positional por compatibilidad con la
    signature original; hoy no influye en la construcción (el override por
    agente se aplica en `resolve_runtime_settings`).
    """
    del agent_name  # nombrado para la signature pero ya resuelto upstream
    if api_key:
        return Claude(id=model_override, api_key=api_key)
    # Sin key: dejamos que Agno levante de su propio fallback (ANTHROPIC_API_KEY
    # del env del proceso). Si tampoco hay, el SDK lanza auth error en arun().
    return Claude(id=model_override)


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
    output_schema: type[Any] | None = None,
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "name": agent_name,
        "model": model_for(agent_name, api_key=api_key, model_override=model_override),
        "description": description,
        "instructions": instructions,
    }
    if output_schema is not None:
        kwargs["output_schema"] = output_schema
    return kwargs


__all__ = [
    "Agent",
    "base_agent_kwargs",
    "model_for",
    "resolve_runtime_settings",
    "session_id_for",
]
