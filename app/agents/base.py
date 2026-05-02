"""Factory base para agentes Agno con configuración común."""

from __future__ import annotations

import os
from typing import Any

from agno.agent import Agent
from agno.models.anthropic import Claude

from app.core.constants import DEFAULT_MODEL


def model_for(agent_name: str) -> Claude:
    """Devuelve el modelo configurado para el agente.

    Permite override por variable de entorno `AGENT_MODEL_{AGENT_NAME}` para
    experimentar con modelos más baratos en agentes simples.
    """
    env_key = f"AGENT_MODEL_{agent_name.upper()}"
    model_id = os.getenv(env_key, DEFAULT_MODEL)
    return Claude(id=model_id)


def session_id_for(agent_name: str, client_slug: str, *parts: str) -> str:
    suffix = "_".join(parts) if parts else ""
    base = f"{agent_name}_{client_slug}"
    return f"{base}_{suffix}" if suffix else base


def base_agent_kwargs(
    agent_name: str,
    description: str,
    instructions: str,
    output_schema: type[Any] | None = None,
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "name": agent_name,
        "model": model_for(agent_name),
        "description": description,
        "instructions": instructions,
    }
    if output_schema is not None:
        kwargs["output_schema"] = output_schema
    return kwargs


__all__ = ["Agent", "base_agent_kwargs", "model_for", "session_id_for"]
