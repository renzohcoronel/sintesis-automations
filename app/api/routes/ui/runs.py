"""Listado de runs por cliente.

El detalle granular del workflow (steps, mensajes por agente, métricas por
step) se persiste en las tablas nativas de Agno (DB configurada vía
`AGNO_DATABASE_URL`). Esta vista
muestra solo el handle del run (`agent_run`).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, templates
from app.api.services.pagination import Paginator
from app.api.services.run_chat import (
    SYSTEM_LABELS,
    build_chat_timeline,
    personas_for_client,
    system_persona_for_client,
)
from app.api.services.run_event_bus import bus
from app.core.exceptions import ClientNotFoundError
from app.db.models.agent_run import AgentRun
from app.db.models.client import Client
from app.db.repositories import client_repo

router = APIRouter(dependencies=[Depends(get_current_user)])

# per_page por defecto. El operador puede cambiarlo desde el selector del pager.
RUNS_PER_PAGE = 25


@router.get("/clients/{client_slug}/runs", response_class=HTMLResponse)
def list_runs(
    client_slug: str,
    request: Request,
    page: int | None = Query(None, ge=1),
    per_page: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))

    total = db.execute(
        select(func.count(AgentRun.id)).where(AgentRun.client_id == client.id)
    ).scalar_one()
    paginator = Paginator.build(
        page=page, per_page=per_page, total=int(total),
        default_per_page=RUNS_PER_PAGE,
    )

    # Tiebreak por id desc: dos runs con el mismo `started_at` (raro pero
    # posible bajo seed o re-trigger inmediato) tienen orden estable entre
    # páginas.
    stmt = (
        select(AgentRun)
        .where(AgentRun.client_id == client.id)
        .order_by(desc(AgentRun.started_at), desc(AgentRun.id))
        .offset(paginator.offset)
        .limit(paginator.limit)
    )
    runs = list(db.execute(stmt).scalars())
    return templates.TemplateResponse(
        request=request,
        name="runs/list.html",
        context={
            "current_client": client,
            "runs": runs,
            "paginator": paginator,
            "pager_base_url": f"/clients/{client.slug}/runs",
        },
    )


@router.get("/runs/{run_id}/chat", response_class=HTMLResponse)
def run_chat(
    run_id: int, request: Request, db: Session = Depends(get_db)
) -> HTMLResponse:
    """Chat-replay del workflow run: agentes y executors como una conversación."""
    run = db.get(AgentRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} no encontrado")
    client = db.get(Client, run.client_id) if run.client_id is not None else None
    timeline = build_chat_timeline(db, run)
    return templates.TemplateResponse(
        request=request,
        name="runs/chat.html",
        context={
            "current_client": client,
            "run": run,
            "timeline": timeline,
            "personas_json": json.dumps(personas_for_client()),
            "system_persona_json": json.dumps(system_persona_for_client()),
            "system_labels_json": json.dumps(SYSTEM_LABELS),
        },
    )


# Eventos del workflow run vía SSE.
#
# Implementación a mano sobre StreamingResponse. Los 5 gotchas que cualquier
# modificación de este endpoint debe respetar (sino se rompe en producción):
#   1. Keepalive cada 15s (`: ping\n\n`) — sin esto, proxies/NAT/browsers
#      cortan idle connections a los 60s.
#   2. `await request.is_disconnected()` en cada loop — sin esto, el productor
#      sigue empujando a la queue indefinidamente cuando el cliente se va.
#   3. Headers anti-buffering (`X-Accel-Buffering: no`) para sobrevivir a un
#      eventual nginx en frente.
#   4. `try/finally` con `bus.unsubscribe(...)` — sino dejamos queues colgadas.
#   5. Multi-line escape: si el JSON tiene `\n`, hay que romperlo en múltiples
#      `data:` lines o el browser corta el evento.
@router.get("/runs/{run_id}/events")
async def run_events(run_id: int, request: Request) -> StreamingResponse:
    queue = bus.subscribe(run_id)

    async def gen() -> AsyncIterator[bytes]:
        try:
            yield b":\n\n"  # flush headers
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=15.0)
                except TimeoutError:
                    yield b": ping\n\n"
                    continue
                if payload is None:  # sentinel = run terminó
                    yield b"event: close\ndata: end\n\n"
                    break
                event_name = (
                    payload.get("event") if isinstance(payload, dict) else "message"
                )
                body = json.dumps(payload, ensure_ascii=False, default=str)
                data_lines = "\n".join(f"data: {line}" for line in body.split("\n"))
                yield f"event: {event_name}\n{data_lines}\n\n".encode()
        finally:
            bus.unsubscribe(run_id, queue)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
