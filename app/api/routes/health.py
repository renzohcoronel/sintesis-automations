"""Endpoints de health: básico y detallado por integración."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.config import settings
from app.core.exceptions import ConfigurationError
from app.db.repositories import client_repo
from app.db.session import SessionLocal
from app.services.notion.client import NotionClient

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/detailed")
async def health_detailed() -> dict[str, Any]:
    """Reporta estado de cada integración (no falla si una está caída)."""
    checks: list[dict[str, Any]] = []

    try:
        notion = NotionClient()
        checks.append(notion.health_check())
    except ConfigurationError as exc:
        checks.append({"ok": False, "service": "notion", "error": str(exc)})

    db = SessionLocal()
    try:
        slugs = [c.slug for c in client_repo.list_active(db)]
    finally:
        db.close()
    checks.append(
        {
            "ok": True,
            "service": "database",
            "active_clients": slugs,
            "lancedb_path": settings.LANCEDB_PATH,
        }
    )

    overall_ok = all(check.get("ok") for check in checks if check.get("service") != "database")
    return {
        "status": "ok" if overall_ok else "degraded",
        "checks": checks,
    }
