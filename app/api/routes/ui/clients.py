"""Vista por cliente: lista de cycles."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, templates
from app.core.exceptions import ClientNotFoundError
from app.db.models.content_cycle import ContentCycle
from app.db.models.content_piece import ContentPiece
from app.db.repositories import client_repo

router = APIRouter()


@router.get("/clients/{client_slug}", response_class=HTMLResponse)
def client_detail(
    client_slug: str, request: Request, db: Session = Depends(get_db)
) -> HTMLResponse:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))

    cycles_stmt = (
        select(ContentCycle)
        .where(ContentCycle.client_id == client.id)
        .order_by(desc(ContentCycle.generated_at))
    )
    cycles = list(db.execute(cycles_stmt).scalars())

    rows = []
    for cycle in cycles:
        total = db.execute(
            select(func.count(ContentPiece.id)).where(ContentPiece.cycle_id == cycle.id)
        ).scalar_one()
        manual = db.execute(
            select(func.count(ContentPiece.id)).where(
                ContentPiece.cycle_id == cycle.id,
                ContentPiece.status == "requiere_revision_manual",
            )
        ).scalar_one()
        rows.append({"cycle": cycle, "total": int(total), "manual_review": int(manual)})

    return templates.TemplateResponse(
        request=request,
        name="clients/detail.html",
        context={"current_client": client, "rows": rows},
    )
