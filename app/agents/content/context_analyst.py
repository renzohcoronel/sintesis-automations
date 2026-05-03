"""Context Analyst: lee OKRs + tendencias + foco de la quincena → brief estratégico."""

from __future__ import annotations

from agno.agent import Agent

from app.agents.base import base_agent_kwargs
from app.core.constants import Provider
from app.core.prompts import load_prompt
from app.schemas.strategic_brief import StrategicBrief


def build_context_analyst(
    *, api_key: str, model_override: str, provider: Provider
) -> Agent:
    return Agent(
        **base_agent_kwargs(
            agent_name="context_analyst",
            description=(
                "Analista de contexto: destila OKRs + tendencias + brand voice "
                "+ foco de la quincena en un brief estratégico accionable."
            ),
            instructions=load_prompt("content/context_analyst.md"),
            api_key=api_key,
            model_override=model_override,
            provider=provider,
            output_schema=StrategicBrief,
        ),
    )
