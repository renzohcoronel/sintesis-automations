"""Sección Ayuda de la UI: documentación estática para usuarios no técnicos.

Cada artículo es un template Jinja en `app/templates/help/`. El contenido
está hardcodeado en HTML — si en el futuro hace falta editarlo desde la UI,
el contrato de URL no cambia (los slugs son estables).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse

from app.api.deps import get_current_user, templates

router = APIRouter(dependencies=[Depends(get_current_user)])

# El orden acá manda el orden visual en el índice.
HELP_ARTICLES: dict[str, dict[str, str]] = {
    "como-funciona": {
        "title": "Cómo funciona la grilla, en 5 minutos",
        "summary": (
            "Un recorrido rápido por el flujo completo: del trigger manual "
            "a la pieza aprobada. Pensado para tu primer día con la herramienta."
        ),
    },
    "entidades": {
        "title": "Las piezas del rompecabezas",
        "summary": (
            "Cliente, Plan, Brand Vault, OKR, Ciclo, Tendencias, Fechas. "
            "Qué es cada cosa y cómo se conectan, con un diagrama."
        ),
    },
    "plan-de-servicio": {
        "title": "Cómo se arma un Plan de Servicio",
        "summary": (
            "El plan define cuántas piezas, en qué plataformas y formatos. "
            "Cómo se reparte mes → quincena, y por qué importa."
        ),
    },
    "brand-vault": {
        "title": "Cómo se escribe un Brand Vault",
        "summary": (
            "Las 6 secciones que los agentes leen para hablar como tu marca: "
            "voz, persona, pilares, SEO, compliance."
        ),
    },
    "agentes": {
        "title": "Los 5 agentes y qué reciben",
        "summary": (
            "Una ficha por agente: qué hace, qué variables tiene disponibles "
            "en su prompt y qué produce. La referencia para editar prompts."
        ),
    },
    "editar-prompts": {
        "title": "Editar prompts sin romper nada",
        "summary": (
            "Reglas de oro al tocar el prompt de un agente: qué se puede "
            "cambiar, qué dejar quieto y cómo verificar que funcionó."
        ),
    },
}


@router.get("/help", response_class=HTMLResponse)
def help_index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="help/index.html",
        context={"articles": HELP_ARTICLES},
    )


@router.get("/help/{slug}", response_class=HTMLResponse)
def help_article(request: Request, slug: str) -> HTMLResponse:
    if slug not in HELP_ARTICLES:
        raise HTTPException(status_code=404, detail="Artículo no encontrado")
    meta = HELP_ARTICLES[slug]
    # Navegación previa/siguiente lineal — no es jerárquica, lectura sugerida.
    slugs = list(HELP_ARTICLES.keys())
    idx = slugs.index(slug)
    prev_slug = slugs[idx - 1] if idx > 0 else None
    next_slug = slugs[idx + 1] if idx < len(slugs) - 1 else None
    return templates.TemplateResponse(
        request=request,
        name=f"help/{slug}.html",
        context={
            "article_slug": slug,
            "article_title": meta["title"],
            "prev": (
                {"slug": prev_slug, "title": HELP_ARTICLES[prev_slug]["title"]}
                if prev_slug
                else None
            ),
            "next": (
                {"slug": next_slug, "title": HELP_ARTICLES[next_slug]["title"]}
                if next_slug
                else None
            ),
        },
    )
