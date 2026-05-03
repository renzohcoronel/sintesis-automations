"""Dashboard de la UI administrativa: lista clientes con conteos rápidos."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db, templates
from app.config import settings
from app.core.constants import DEFAULT_MODEL
from app.db.models.content_cycle import ContentCycle
from app.db.models.content_piece import ContentPiece
from app.db.repositories import client_repo
from app.jobs.scheduler import inspect_biweekly_health

router = APIRouter()


def _build_system_status() -> dict[str, dict[str, str]]:
    """Arma los 3 indicadores del panel de Estado.

    Track A: lee del env y constants. Track B (post-Unit 5+6) reemplazará
    estas dos lecturas por `app_settings_repo.get(...)` con fallback a env.
    Mantener el shape `{status, detail}` para no romper el partial.
    """
    api_key_present = bool(settings.ANTHROPIC_API_KEY)
    key_status = {
        "status": "ok" if api_key_present else "warning",
        "detail": "Configurada (env)" if api_key_present else "No configurada",
    }
    model_status = {
        "status": "ok",
        "detail": DEFAULT_MODEL,
    }
    health = inspect_biweekly_health()
    scheduler_status = {
        "status": str(health["status"]),
        "detail": str(health["detail"]),
    }
    return {
        "key_status": key_status,
        "model_status": model_status,
        "scheduler_status": scheduler_status,
    }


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
    context: dict[str, object] = {"rows": rows, **_build_system_status()}
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context=context,
    )
