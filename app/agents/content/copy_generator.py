"""Copy Generator (modo retry single-pieza).

Se llama solo cuando una pieza del batch falló validación. Recibe la pieza
fallida + las hermanas ya aprobadas (para coherencia) + las violaciones
específicas a corregir. Devuelve un `CopyContent` con el `skeleton_id` de
la pieza fallida.

El batch coherente lo produce `copy_batch_generator.py`.
"""

from __future__ import annotations

from agno.agent import Agent

from app.agents.base import base_agent_kwargs
from app.core.constants import Provider
from app.core.prompts import load_prompt
from app.schemas.content_piece import CopyContent
from app.tools.brand_vault_tools import get_brand_vault_context


def build_copy_generator(
    *, api_key: str, model_override: str, provider: Provider
) -> Agent:
    return Agent(
        **base_agent_kwargs(
            agent_name="copy_generator",
            description=(
                "Copywriter en modo retry: corrige una pieza fallida sin "
                "romper la coherencia con las hermanas del batch."
            ),
            instructions=load_prompt("content/copy_generator.md"),
            api_key=api_key,
            model_override=model_override,
            provider=provider,
            output_schema=CopyContent,
        ),
        tools=[get_brand_vault_context],
    )
