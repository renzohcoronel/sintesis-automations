"""Dashboard de la UI administrativa: lista clientes con conteos rápidos."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.base import resolve_runtime_settings
from app.api.deps import get_db, templates
from app.core.constants import MODEL_CATALOG, PROVIDER_LABELS
from app.db.models.content_cycle import ContentCycle
from app.db.models.content_piece import ContentPiece
from app.db.repositories import client_repo
from app.jobs.scheduler import inspect_biweekly_health

router = APIRouter()


def _build_system_status(db: Session) -> dict[str, dict[str, str]]:
    """Arma los 3 indicadores del panel de Estado.

    Resuelve el snapshot real (SQLite source-of-truth, sin env fallback) vía
    `resolve_runtime_settings`, igual que la UI /settings — el dashboard
    refleja exactamente lo que correrá el próximo run. context_analyst es
    representativo: los 5 agentes usan la misma resolución salvo override
    explícito por agente.
    """
    api_key, model_id, provider = resolve_runtime_settings(db, "context_analyst")
    provider_label = PROVIDER_LABELS.get(provider, provider)

    if api_key:
        key_status = {
            "status": "ok",
            "detail": f"Configurada ({provider_label})",
        }
    else:
        key_status = {
            "status": "warning",
            "detail": f"No configurada ({provider_label}) — runs fallarán con auth error",
        }

    # Display del modelo: enriquecer con el display_name del catálogo si está,
    # sino mostrar el id pelado.
    catalog_entry = next(
        (e for e in MODEL_CATALOG.get(provider, []) if e["id"] == model_id),
        None,
    )
    model_detail = (
        f"{catalog_entry['display_name']} ({model_id}) — {provider_label}"
        if catalog_entry is not None
        else f"{model_id} — {provider_label}"
    )
    model_status = {"status": "ok", "detail": model_detail}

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
    context: dict[str, object] = {"rows": rows, **_build_system_status(db)}
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context=context,
    )
