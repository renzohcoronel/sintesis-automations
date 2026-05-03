"""UI del Brand Vault editor: GET form + POST save con reindex en background."""

from __future__ import annotations

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Form,
    HTTPException,
    Query,
    Request,
)
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, templates
from app.api.services import brand_vault_editor
from app.api.services.brand_vault_editor import (
    MAX_CONTENT_BYTES,
    BrandVaultEditError,
)
from app.api.services.pagination import Paginator
from app.core.exceptions import ClientNotFoundError
from app.core.logging import get_logger
from app.db.repositories import brand_vault_edit_repo, client_repo

logger = get_logger(__name__)
router = APIRouter(dependencies=[Depends(get_current_user)])

# History panel: 20 entradas por página mantiene el panel digerible. Los
# saves repetidos (rolling) hacen que crezca rápido cuando el operador itera.
HISTORY_PER_PAGE = 20


def _render_editor(
    request: Request,
    client_slug: str,
    db: Session,
    *,
    content: str | None = None,
    form_error: str | None = None,
    success: str | None = None,
    status_code: int = 200,
    page: int | None = None,
    per_page: int | None = None,
) -> HTMLResponse:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))
    if content is None:
        content = brand_vault_editor.read_vault(db, client_slug)
    history_total = brand_vault_edit_repo.count_by_client(db, client.id)
    paginator = Paginator.build(
        page=page, per_page=per_page, total=history_total,
        default_per_page=HISTORY_PER_PAGE,
    )
    history = brand_vault_edit_repo.list_by_client(
        db, client.id, limit=paginator.limit, offset=paginator.offset
    )
    # `latest` siempre es la entrada más reciente, NO la primera de la página
    # actual — sino el panel "última edición" cambia al paginar y miente.
    latest_list = brand_vault_edit_repo.list_by_client(db, client.id, limit=1)
    latest = latest_list[0] if latest_list else None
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
            "paginator": paginator,
            "pager_base_url": f"/clients/{client.slug}/brand-vault",
        },
        status_code=status_code,
    )


@router.get("/clients/{client_slug}/brand-vault", response_class=HTMLResponse)
def brand_vault_form(
    client_slug: str,
    request: Request,
    page: int | None = Query(None, ge=1),
    per_page: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    return _render_editor(
        request, client_slug, db, page=page, per_page=per_page,
    )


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
        sha, size_bytes = brand_vault_editor.save_vault(db, client.slug, content)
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
