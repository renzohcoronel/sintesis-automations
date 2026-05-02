"""UI de prompts: lista + editor con persistencia en SQLite (F2.R7)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from app.api.deps import get_db, templates
from app.core.logging import get_logger
from app.db.repositories import prompt_repo

logger = get_logger(__name__)
router = APIRouter()

MAX_PROMPT_BYTES = 200 * 1024  # 200 KB por prompt


@router.get("/prompts", response_class=HTMLResponse)
def list_prompts(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    prompts = prompt_repo.list_all(db)
    return templates.TemplateResponse(
        request=request,
        name="prompts/list.html",
        context={"prompts": prompts},
    )


@router.get("/prompts/{name:path}/edit", response_class=HTMLResponse)
def edit_prompt_form(
    name: str, request: Request, db: Session = Depends(get_db)
) -> HTMLResponse:
    prompt = prompt_repo.get_by_name(db, name)
    if prompt is None:
        raise HTTPException(status_code=404, detail=f"Prompt '{name}' no encontrado")
    versions = prompt_repo.list_versions(db, name, limit=10)
    return templates.TemplateResponse(
        request=request,
        name="prompts/edit.html",
        context={
            "prompt": prompt,
            "content": prompt.content,
            "versions": versions,
            "form_error": None,
            "max_bytes": MAX_PROMPT_BYTES,
        },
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
        versions = prompt_repo.list_versions(db, name, limit=10)
        return templates.TemplateResponse(
            request=request,
            name="prompts/edit.html",
            context={
                "prompt": existing,
                "content": cleaned,
                "versions": versions,
                "form_error": error,
                "max_bytes": MAX_PROMPT_BYTES,
            },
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
