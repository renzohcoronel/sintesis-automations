"""Copy Generator: redacta copy + cta + hashtags + design_notes para una pieza."""

from __future__ import annotations

import json
from typing import Any

from agno.agent import Agent

from app.agents.base import base_agent_kwargs
from app.core.logging import get_logger
from app.core.prompts import load_prompt
from app.schemas.content_piece import ContentPiece
from app.tools.brand_vault_tools import get_brand_vault_context

logger = get_logger(__name__)


def build_copy_generator() -> Agent:
    return Agent(
        **base_agent_kwargs(
            agent_name="copy_generator",
            description="Copywriter del equipo de contenido.",
            instructions=load_prompt("content/copy_generator.md"),
            output_schema=ContentPiece,
        ),
        tools=[get_brand_vault_context],
    )


async def run_copy_generator(
    piece: ContentPiece,
    client_slug: str,
    feedback_from_validators: list[str] | None = None,
) -> ContentPiece:
    payload = {
        "client_slug": client_slug,
        "piece": piece.model_dump(mode="json"),
        "feedback_from_validators": feedback_from_validators or [],
    }
    agent = build_copy_generator()
    response = await agent.arun(
        "Generá el copy para la pieza descrita en el siguiente JSON:\n\n"
        f"{json.dumps(payload, ensure_ascii=False, default=str)}"
    )
    content: Any = getattr(response, "content", response)
    if isinstance(content, ContentPiece):
        result = content
    elif isinstance(content, dict):
        result = ContentPiece.model_validate(content)
    else:
        result = ContentPiece.model_validate_json(str(content))
    # forzar coherencia: el agente no debe cambiar la planificación.
    return result.model_copy(
        update={
            "date": piece.date,
            "platform": piece.platform,
            "pillar": piece.pillar,
            "format": piece.format,
            "theme": piece.theme,
        }
    )
