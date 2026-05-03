"""UI de prompts: lista + editor con persistencia en SQLite (F2.R7)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, templates
from app.api.services.pagination import Paginator
from app.core.logging import get_logger
from app.db.models.prompt import Prompt
from app.db.repositories import prompt_repo

logger = get_logger(__name__)
router = APIRouter(dependencies=[Depends(get_current_user)])

MAX_PROMPT_BYTES = 200 * 1024  # 200 KB por prompt
PROMPTS_PER_PAGE = 25
PROMPT_VERSIONS_PER_PAGE = 10

# Mapeo prompt → ancla de la ficha en /help/agentes. Permite cerrar el loop
# editor → documentación de variables disponibles para usuarios no técnicos.
PROMPT_HELP_ANCHORS: dict[str, str] = {
    "content/context_analyst.md": "context-analyst",
    "content/ideator.md": "ideator",
    "content/calendarizer.md": "calendarizer",
    "content/copy_batch_generator.md": "copy-batch",
    "content/copy_generator.md": "copy-retry",
}


def _render_edit(
    request: Request,
    db: Session,
    *,
    prompt: Prompt,
    content: str,
    versions_page: int | None,
    versions_per_page: int | None,
    form_error: str | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    versions_total = prompt_repo.count_versions(db, prompt.name)
    versions_paginator = Paginator.build(
        page=versions_page,
        per_page=versions_per_page,
        total=versions_total,
        default_per_page=PROMPT_VERSIONS_PER_PAGE,
    )
    versions = prompt_repo.list_versions(
        db,
        prompt.name,
        limit=versions_paginator.limit,
        offset=versions_paginator.offset,
    )
    return templates.TemplateResponse(
        request=request,
        name="prompts/edit.html",
        context={
            "prompt": prompt,
            "content": content,
            "versions": versions,
            "form_error": form_error,
            "max_bytes": MAX_PROMPT_BYTES,
            "paginator": versions_paginator,
            "pager_base_url": f"/prompts/{prompt.name}/edit",
            "help_anchor": PROMPT_HELP_ANCHORS.get(prompt.name),
        },
        status_code=status_code,
    )


@router.get("/prompts", response_class=HTMLResponse)
def list_prompts(
    request: Request,
    page: int | None = Query(None, ge=1),
    per_page: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    total = db.execute(select(func.count(Prompt.name))).scalar_one()
    paginator = Paginator.build(
        page=page, per_page=per_page, total=int(total),
        default_per_page=PROMPTS_PER_PAGE,
    )
    prompts = list(
        db.execute(
            select(Prompt)
            .order_by(Prompt.name)
            .offset(paginator.offset)
            .limit(paginator.limit)
        ).scalars()
    )
    return templates.TemplateResponse(
        request=request,
        name="prompts/list.html",
        context={
            "prompts": prompts,
            "paginator": paginator,
            "pager_base_url": "/prompts",
        },
    )


@router.get("/prompts/{name:path}/edit", response_class=HTMLResponse)
def edit_prompt_form(
    name: str,
    request: Request,
    page: int | None = Query(None, ge=1),
    per_page: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    prompt = prompt_repo.get_by_name(db, name)
    if prompt is None:
        raise HTTPException(status_code=404, detail=f"Prompt '{name}' no encontrado")
    return _render_edit(
        request, db,
        prompt=prompt,
        content=prompt.content,
        versions_page=page,
        versions_per_page=per_page,
    )


@router.post("/prompts/{name:path}/edit", response_class=HTMLResponse)
def edit_prompt(
    name: str,
    request: Request,
    content: str = Form(""),
    db: Session = Depends(get_db),
) -> Response:
    existing = prompt_repo.get_by_name(db, name)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Prompt '{name}' no encontrado")

    cleaned = content
    encoded = cleaned.encode("utf-8")
    error: str | None = None
    if not cleaned.strip():
        error = "El contenido no puede estar vacío."
    elif len(encoded) > MAX_PROMPT_BYTES:
        error = (
            f"El prompt excede {MAX_PROMPT_BYTES} bytes "
            f"(tiene {len(encoded)})."
        )

    if error:
        return _render_edit(
            request, db,
            prompt=existing,
            content=cleaned,
            versions_page=None,
            versions_per_page=None,
            form_error=error,
            status_code=422,
        )

    updated = prompt_repo.upsert(db, name=name, content=cleaned)
    logger.info(
        "prompt_updated_via_ui",
        name=name,
        version=updated.version,
        size_bytes=len(encoded),
    )
    return RedirectResponse(url="/prompts", status_code=303)
