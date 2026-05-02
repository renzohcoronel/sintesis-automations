"""Dashboard de la UI administrativa: lista clientes con conteos rápidos."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, templates
from app.db.models.content_cycle import ContentCycle
from app.db.models.content_piece import ContentPiece
from app.db.repositories import client_repo

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    rows = []
    for client in client_repo.list_active(db):
        cycles_count = db.execute(
            select(func.count(ContentCycle.id)).where(ContentCycle.client_id == client.id)
        ).scalar_one()
        manual_review_count = db.execute(
            select(func.count(ContentPiece.id))
            .join(ContentCycle, ContentPiece.cycle_id == ContentCycle.id)
            .where(
                ContentCycle.client_id == client.id,
                ContentPiece.status == "requiere_revision_manual",
            )
        ).scalar_one()
        rows.append(
            {
                "client": client,
                "cycles_count": int(cycles_count),
                "manual_review_count": int(manual_review_count),
            }
        )
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={"rows": rows},
    )
