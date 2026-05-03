"""Sync MANUAL a Notion DB Grilla desde la UI (F2.R10).

Dos endpoints:
- POST /pieces/{id}/sync-notion: sincroniza una pieza.
- POST /clients/{slug}/cycles/{id}/sync-notion: sincroniza todas las pieces del cycle.

Sin lógica automática en el coordinator: el sync solo ocurre cuando el operador
clickea el botón.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, templates
from app.api.services import notion_sync
from app.core.exceptions import ClientNotFoundError
from app.core.logging import get_logger
from app.db.models.content_cycle import ContentCycle
from app.db.repositories import client_repo, content_piece_repo

logger = get_logger(__name__)
router = APIRouter(dependencies=[Depends(get_current_user)])


@router.post("/pieces/{piece_id}/sync-notion", response_class=HTMLResponse)
def sync_piece_to_notion(
    piece_id: int, request: Request, db: Session = Depends(get_db)
) -> HTMLResponse:
    piece = content_piece_repo.get_by_id(db, piece_id)
    if piece is None:
        raise HTTPException(status_code=404, detail=f"Piece {piece_id} no encontrada")
    cycle = db.get(ContentCycle, piece.cycle_id)
    if cycle is None:
        raise HTTPException(status_code=404, detail="Cycle huérfano")
    client = client_repo.get_by_id(db, cycle.client_id)
    if client is None:
        raise HTTPException(status_code=404, detail="Cliente del cycle no existe")

    result = notion_sync.sync_piece(db, piece=piece, client=client, cycle=cycle)
    logger.info(
        "ui_notion_sync_piece",
        piece_id=piece_id,
        ok=result.ok,
        error=result.error,
    )
    return templates.TemplateResponse(
        request=request,
        name="_components/notion_sync_result.html",
        context={"result": result, "scope": "piece"},
    )


@router.post(
    "/clients/{client_slug}/cycles/{cycle_id}/sync-notion", response_class=HTMLResponse
)
def sync_cycle_to_notion(
    client_slug: str,
    cycle_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))
    cycle = db.get(ContentCycle, cycle_id)
    if cycle is None or cycle.client_id != client.id:
        raise HTTPException(status_code=404, detail=f"Cycle {cycle_id} no encontrado")

    pieces = content_piece_repo.get_by_cycle(db, cycle_id)
    summary = notion_sync.sync_cycle(db, cycle=cycle, client=client, pieces=pieces)
    logger.info(
        "ui_notion_sync_cycle",
        cycle_id=cycle_id,
        client_slug=client_slug,
        total=summary.total,
        ok=summary.ok,
        failed=summary.failed,
    )
    return templates.TemplateResponse(
        request=request,
        name="_components/notion_sync_result.html",
        context={"summary": summary, "scope": "cycle"},
    )
