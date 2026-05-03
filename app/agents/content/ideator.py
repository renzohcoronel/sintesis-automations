"""Ideator: brief estratégico → lista de ideas de contenido (sin calendarizar)."""

from __future__ import annotations

from agno.agent import Agent

from app.agents.base import base_agent_kwargs
from app.core.constants import Provider
from app.core.prompts import load_prompt
from app.schemas.strategic_brief import ContentIdeas


def build_ideator(*, api_key: str, model_override: str, provider: Provider) -> Agent:
    return Agent(
        **base_agent_kwargs(
            agent_name="ideator",
            description=(
                "Ideador: a partir del brief estratégico genera N ideas de "
                "contenido (más que la grilla, para tener material a elegir)."
            ),
            instructions=load_prompt("content/ideator.md"),
            api_key=api_key,
            model_override=model_override,
            provider=provider,
            output_schema=ContentIdeas,
        ),
    )
