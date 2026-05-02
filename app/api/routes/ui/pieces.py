"""Detalle de pieza: render base + handlers HITL (override + edit)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.api.deps import get_db, templates
from app.db.models.content_cycle import ContentCycle
from app.db.repositories import client_repo, content_piece_repo

router = APIRouter()


@router.get("/pieces/{piece_id}", response_class=HTMLResponse)
def piece_detail(
    piece_id: int, request: Request, db: Session = Depends(get_db)
) -> HTMLResponse:
    piece = content_piece_repo.get_by_id(db, piece_id)
    if piece is None:
        raise HTTPException(status_code=404, detail=f"Piece {piece_id} no encontrada")
    cycle = db.get(ContentCycle, piece.cycle_id)
    if cycle is None:
        raise HTTPException(status_code=404, detail="Cycle huérfano")
    client = client_repo.get_by_id(db, cycle.client_id)
    return templates.TemplateResponse(
        request=request,
        name="pieces/detail.html",
        context={
            "current_client": client,
            "cycle": cycle,
            "piece": piece,
            "edit_values": None,
            "edit_error": None,
        },
    )
