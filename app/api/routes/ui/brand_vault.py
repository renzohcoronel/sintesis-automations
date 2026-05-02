"""UI del Brand Vault editor: GET form + POST save con reindex en background."""

from __future__ import annotations

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Form,
    HTTPException,
    Request,
)
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.api.deps import get_db, templates
from app.api.services import brand_vault_editor
from app.api.services.brand_vault_editor import (
    MAX_CONTENT_BYTES,
    BrandVaultEditError,
)
from app.core.exceptions import ClientNotFoundError
from app.core.logging import get_logger
from app.db.repositories import brand_vault_edit_repo, client_repo

logger = get_logger(__name__)
router = APIRouter()


def _render_editor(
    request: Request,
    client_slug: str,
    db: Session,
    *,
    content: str | None = None,
    form_error: str | None = None,
    success: str | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))
    if content is None:
        content = brand_vault_editor.read_vault(client_slug)
    history = brand_vault_edit_repo.list_by_client(db, client.id, limit=20)
    latest = history[0] if history else None
    return templates.TemplateResponse(
        request=request,
        name="clients/brand_vault.html",
        context={
            "current_client": client,
            "content": content,
            "history": history,
            "latest": latest,
            "form_error": form_error,
            "success": success,
            "max_bytes": MAX_CONTENT_BYTES,
        },
        status_code=status_code,
    )


@router.get("/clients/{client_slug}/brand-vault", response_class=HTMLResponse)
def brand_vault_form(
    client_slug: str, request: Request, db: Session = Depends(get_db)
) -> HTMLResponse:
    return _render_editor(request, client_slug, db)


@router.post("/clients/{client_slug}/brand-vault", response_class=HTMLResponse)
def brand_vault_save(
    client_slug: str,
    request: Request,
    background_tasks: BackgroundTasks,
    content: str = Form(""),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))

    try:
        path, sha, size_bytes = brand_vault_editor.save_vault(client.slug, content)
    except BrandVaultEditError as exc:
        return _render_editor(
            request,
            client_slug,
            db,
            content=content,
            form_error=str(exc),
            status_code=422,
        )

    edit = brand_vault_edit_repo.create_pending(
        db,
        client_id=client.id,
        content_hash=sha,
        content_size_bytes=size_bytes,
    )
    background_tasks.add_task(
        brand_vault_editor.reindex_in_background,
        edit_id=edit.id,
        client_slug=client.slug,
        source_path=str(path),
    )
    logger.info(
        "brand_vault_saved",
        client_slug=client.slug,
        edit_id=edit.id,
        size_bytes=size_bytes,
    )
    return _render_editor(
        request,
        client_slug,
        db,
        content=content,
        success=(
            "Brand Vault guardado. La reindexación corre en background — "
            "refrescá esta página o esperá unos segundos para ver el status final."
        ),
    )
