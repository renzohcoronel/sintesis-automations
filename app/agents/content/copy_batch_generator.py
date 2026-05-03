"""Copy Batch Generator: en UNA sola call del LLM produce los copies de TODAS
las piezas de la quincena, con coherencia narrativa cross-pieza.

Reemplaza al loop per-pieza del Copy Generator anterior. El loop per-pieza
sigue existiendo (en `copy_generator.py`) **solo** como modo de retry para
piezas que fallaron validación — recibe la pieza fallida, sus hermanas del
batch como contexto, y las violaciones específicas a corregir.
"""

from __future__ import annotations

from agno.agent import Agent

from app.agents.base import base_agent_kwargs
from app.core.constants import Provider
from app.core.prompts import load_prompt
from app.schemas.content_piece import BatchCopyOutput
from app.tools.brand_vault_tools import get_brand_vault_context


def build_copy_batch_generator(
    *, api_key: str, model_override: str, provider: Provider
) -> Agent:
    return Agent(
        **base_agent_kwargs(
            agent_name="copy_batch_generator",
            description=(
                "Copywriter que escribe los copies de toda la quincena en un "
                "solo pass, con coherencia narrativa entre piezas (sin "
                "repetir hooks, con callbacks, con progresión)."
            ),
            instructions=load_prompt("content/copy_batch_generator.md"),
            api_key=api_key,
            model_override=model_override,
            provider=provider,
            output_schema=BatchCopyOutput,
        ),
        tools=[get_brand_vault_context],
    )
