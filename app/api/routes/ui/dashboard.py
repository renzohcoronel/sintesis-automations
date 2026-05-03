"""Dashboard de la UI administrativa: lista clientes con conteos rápidos."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.base import resolve_runtime_settings
from app.api.deps import get_db, templates
from app.api.services.pagination import Paginator
from app.core.constants import MODEL_CATALOG, PROVIDER_LABELS
from app.db.models.client import Client
from app.db.models.content_cycle import ContentCycle
from app.db.models.content_piece import ContentPiece

router = APIRouter()

# Dashboard muestra solo clientes activos. per_page bajo porque cada fila
# dispara 2 subqueries (cycles_count + manual_review_count).
DASHBOARD_PER_PAGE = 10


def _build_system_status(db: Session) -> dict[str, dict[str, str]]:
    """Arma los indicadores del panel de Estado.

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

    return {
        "key_status": key_status,
        "model_status": model_status,
    }


@router.get("/", response_class=HTMLResponse)
def dashboard(
    request: Request,
    page: int | None = Query(None, ge=1),
    per_page: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    total = db.execute(
        select(func.count(Client.id)).where(Client.is_active.is_(True))
    ).scalar_one()
    paginator = Paginator.build(
        page=page, per_page=per_page, total=int(total),
        default_per_page=DASHBOARD_PER_PAGE,
    )

    page_clients = list(
        db.execute(
            select(Client)
            .where(Client.is_active.is_(True))
            .order_by(Client.slug, Client.id)
            .offset(paginator.offset)
            .limit(paginator.limit)
        ).scalars()
    )

    rows = []
    for client in page_clients:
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
    context: dict[str, object] = {
        "rows": rows,
        "paginator": paginator,
        "pager_base_url": "/",
        **_build_system_status(db),
    }
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context=context,
    )
