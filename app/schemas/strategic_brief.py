"""Schemas Pydantic para los outputs intermedios del Workflow Agno.

`StrategicBrief` lo emite el Context Analyst; `ContentIdeas` lo emite el
Ideador. Estos no se persisten en SQLite — viven en `session_state` durante
el run del workflow.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class StrategicBrief(BaseModel):
    """Brief estratégico producido por el Context Analyst."""

    summary: str = Field(
        description="Resumen ejecutivo de la quincena (3-5 oraciones)."
    )
    key_themes: list[str] = Field(
        description="Temas/ángulos sobre los que conviene apoyarse este ciclo.",
        min_length=1,
        max_length=10,
    )
    avoid: list[str] = Field(
        default_factory=list,
        description="Cosas a evitar (sensibilidades del momento, fatiga de tema, etc.).",
    )
    objective_focus: str = Field(
        description="Cuál de los OKRs/objetivos del cliente conviene priorizar y por qué."
    )


class ContentIdea(BaseModel):
    """Idea de contenido sin calendarizar (sin fecha/plataforma/formato)."""

    title: str = Field(description="Título corto que identifique la idea.")
    angle: str = Field(description="Enfoque o gancho narrativo.")
    rationale: str = Field(description="Por qué esta idea sirve al brief.")
    suggested_pillar: str = Field(
        description=(
            "Pilar sugerido (educativo / venta / comunidad / autoridad u otro "
            "que tenga sentido para el cliente). El calendarizador puede "
            "ajustarlo."
        )
    )


class ContentIdeas(BaseModel):
    """Wrapper Pydantic del output del Ideador."""

    ideas: list[ContentIdea] = Field(min_length=1, max_length=200)
