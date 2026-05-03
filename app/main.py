"""Bootstrap de la app FastAPI.

El servidor se bindea SIEMPRE a 127.0.0.1 cuando se invoca como `python -m app.main`.
Para exponerlo en otra interfaz, setear `ALLOW_NON_LOOPBACK=1` (escape hatch
documentado; ahora la auth por cookie sessions es el control primario, el bind
queda como defensa en profundidad).
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import OperationalError
from starlette.middleware.sessions import SessionMiddleware

from app.api.routes import clients, health, triggers
from app.api.routes.ui import auth as ui_auth
from app.api.routes.ui import brand_vault as ui_brand_vault
from app.api.routes.ui import clients as ui_clients
from app.api.routes.ui import cycles as ui_cycles
from app.api.routes.ui import dashboard as ui_dashboard
from app.api.routes.ui import help as ui_help
from app.api.routes.ui import notion_sync as ui_notion_sync
from app.api.routes.ui import pieces as ui_pieces
from app.api.routes.ui import prompts as ui_prompts
from app.api.routes.ui import runs as ui_runs
from app.api.routes.ui import service_plans as ui_service_plans
from app.api.routes.ui import settings as ui_settings
from app.api.routes.ui import triggers as ui_triggers
from app.api.routes.ui import users as ui_users
from app.config import settings
from app.core.exceptions import ConfigurationError
from app.core.logging import get_logger, setup_logging
from app.core.prompts import seed_prompts_if_empty
from app.knowledge.brand_vault_loader import seed_brand_vaults_if_empty

setup_logging(settings.LOG_LEVEL)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Tolerar tabla `prompts` ausente: si Alembic no se aplicó todavía,
    # el seed loggea y continúa en lugar de bloquear el startup.
    try:
        seeded = seed_prompts_if_empty()
    except OperationalError as exc:
        logger.warning(
            "prompts_seed_skipped",
            reason="tabla `prompts` inexistente — corré `alembic upgrade head`",
            error=str(exc),
        )
    else:
        if seeded:
            logger.info("prompts_seeded_from_disk", count=seeded)

    # Brand Vault: misma estrategia que prompts. Source-of-truth = SQLite.
    # Los .md en brand_vaults/ son ficción versionada post-seed.
    try:
        seeded_vaults = seed_brand_vaults_if_empty()
    except OperationalError as exc:
        logger.warning(
            "brand_vaults_seed_skipped",
            reason="tabla `brand_vaults` inexistente — corré `alembic upgrade head`",
            error=str(exc),
        )
    else:
        if seeded_vaults:
            logger.info("brand_vaults_seeded_from_disk", count=seeded_vaults)

    yield


if not settings.SECRET_KEY:
    raise ConfigurationError(
        "SECRET_KEY no está configurado. Generá uno y agregalo a .env:\n"
        "  python -c \"import secrets; print(secrets.token_urlsafe(32))\""
    )

app = FastAPI(
    title="Agno Marketing",
    description="Sistema multi-agente para generación de contenido en agencia de marketing",
    version="0.1.0",
    lifespan=lifespan,
)

# SessionMiddleware firma la cookie con SECRET_KEY (itsdangerous) y expone
# `request.session` como dict mutable. `max_age` = 30 días sliding (Starlette
# re-firma la cookie en cada response). `https_only` queda False mientras la
# app corre en loopback; flipear en el follow-up que retire el bind hardcoded.
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.SECRET_KEY,
    session_cookie="sintesis_session",
    max_age=60 * 60 * 24 * 30,
    same_site="lax",
    https_only=False,
)

app.mount("/static", StaticFiles(directory="app/static"), name="static")

app.include_router(health.router)
app.include_router(clients.router, prefix="/api/clients", tags=["clients"])
app.include_router(triggers.router, prefix="/api/triggers", tags=["triggers"])

# Único router sin `Depends(get_current_user)`: punto de entrada anónimo.
app.include_router(ui_auth.router, tags=["auth"])

app.include_router(ui_dashboard.router, tags=["ui"])
app.include_router(ui_clients.router, tags=["ui"])
app.include_router(ui_cycles.router, tags=["ui"])
app.include_router(ui_pieces.router, tags=["ui"])
app.include_router(ui_runs.router, tags=["ui"])
app.include_router(ui_triggers.router, tags=["ui"])
app.include_router(ui_brand_vault.router, tags=["ui"])
app.include_router(ui_prompts.router, tags=["ui"])
app.include_router(ui_notion_sync.router, tags=["ui"])
app.include_router(ui_service_plans.router, tags=["ui"])
app.include_router(ui_settings.router, tags=["ui"])
app.include_router(ui_users.router, tags=["ui"])
app.include_router(ui_help.router, tags=["ui"])


if __name__ == "__main__":
    import uvicorn

    host = "127.0.0.1"
    if os.getenv("ALLOW_NON_LOOPBACK") == "1":
        host = os.getenv("BIND_HOST", "127.0.0.1")
        logger.warning(
            "non_loopback_bind_enabled",
            host=host,
            reason="ALLOW_NON_LOOPBACK=1 set; auth requerido en Fase 2",
        )
    uvicorn.run(app, host=host, port=8000)
