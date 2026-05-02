"""Sync MANUAL desde la UI a Notion DB Grilla.

NUNCA se ejecuta automáticamente — el coordinator no toca Notion.
El operador decide cuándo sincronizar (botón en UI). Si la pieza ya tiene
`notion_page_id`, hace `update_page`; si no, `create_page`.

Notion DB Grilla debe tener `aprobado_con_override` agregado al ENUM de Status
manualmente; sino, el sync de pieces con ese status fallará con error claro
del SDK de Notion.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.config import settings
from app.core.exceptions import ConfigurationError, ExternalServiceError
from app.core.logging import get_logger
from app.db.models.client import Client
from app.db.models.content_cycle import ContentCycle
from app.db.models.content_piece import ContentPiece
from app.services.notion.databases import NotionDatabases

logger = get_logger(__name__)


class NotionSyncError(Exception):
    """Falla de configuración o del SDK de Notion durante el sync."""


@dataclass
class PieceSyncResult:
    piece_id: int
    ok: bool
    notion_page_id: str | None
    error: str | None


@dataclass
class CycleSyncResult:
    cycle_id: int
    total: int
    ok: int
    failed: int
    pieces: list[PieceSyncResult]


def _ensure_configured() -> None:
    if not settings.NOTION_TOKEN:
        raise NotionSyncError(
            "NOTION_TOKEN no configurado. Settealo en .env antes de sincronizar."
        )
    if not settings.NOTION_DB_CONTENT_GRID:
        raise NotionSyncError(
            "NOTION_DB_CONTENT_GRID no configurada. Settealo en .env antes de sincronizar."
        )


def sync_piece(
    db: Session,
    *,
    piece: ContentPiece,
    client: Client,
    cycle: ContentCycle,
    databases: NotionDatabases | None = None,
) -> PieceSyncResult:
    """Sincroniza una pieza individual: crea o actualiza la página de Notion."""
    try:
        _ensure_configured()
    except NotionSyncError as exc:
        return PieceSyncResult(piece_id=piece.id, ok=False, notion_page_id=None, error=str(exc))

    db_helper = databases
    if db_helper is None:
        try:
            db_helper = NotionDatabases()
        except (ConfigurationError, ExternalServiceError) as exc:
            return PieceSyncResult(
                piece_id=piece.id, ok=False, notion_page_id=None, error=str(exc)
            )

    title = piece.title or piece.theme
    client_rel = client.notion_page_id or None
    cycle_rel = cycle.notion_page_id or None

    try:
        if piece.notion_page_id:
            db_helper.update_content_piece(
                piece.notion_page_id,
                client_relation_id=client_rel,
                cycle_relation_id=cycle_rel,
                title=title,
                publication_date=piece.date,
                platform=piece.platform,
                pillar=piece.pillar,
                content_format=piece.format,
                copy=piece.copy,
                cta=piece.cta,
                hashtags=list(piece.hashtags or []),
                design_notes=piece.design_notes,
                status=piece.status,
            )
            page_id = piece.notion_page_id
        else:
            response = db_helper.create_content_piece(
                client_relation_id=client_rel,
                cycle_relation_id=cycle_rel,
                title=title,
                publication_date=piece.date,
                platform=piece.platform,
                pillar=piece.pillar,
                content_format=piece.format,
                copy=piece.copy,
                cta=piece.cta,
                hashtags=list(piece.hashtags or []),
                design_notes=piece.design_notes,
                status=piece.status,
            )
            page_id = str(response.get("id", ""))
            piece.notion_page_id = page_id
    except (ExternalServiceError, RuntimeError, ConfigurationError) as exc:
        logger.warning(
            "notion_piece_sync_failed",
            piece_id=piece.id,
            cycle_id=cycle.id,
            error=str(exc),
        )
        return PieceSyncResult(piece_id=piece.id, ok=False, notion_page_id=None, error=str(exc))

    piece.notion_synced_at = datetime.utcnow()
    db.commit()
    db.refresh(piece)
    logger.info(
        "notion_piece_synced",
        piece_id=piece.id,
        notion_page_id=page_id,
        cycle_id=cycle.id,
    )
    return PieceSyncResult(piece_id=piece.id, ok=True, notion_page_id=page_id, error=None)


def sync_cycle(
    db: Session,
    *,
    cycle: ContentCycle,
    client: Client,
    pieces: list[ContentPiece],
) -> CycleSyncResult:
    """Sincroniza todas las pieces del cycle. Reusa la misma instancia de NotionDatabases."""
    results: list[PieceSyncResult] = []
    db_helper: NotionDatabases | None
    try:
        _ensure_configured()
        db_helper = NotionDatabases()
    except (NotionSyncError, ConfigurationError, ExternalServiceError) as exc:
        for piece in pieces:
            results.append(
                PieceSyncResult(
                    piece_id=piece.id, ok=False, notion_page_id=None, error=str(exc)
                )
            )
        return CycleSyncResult(
            cycle_id=cycle.id, total=len(pieces), ok=0, failed=len(pieces), pieces=results
        )

    for piece in pieces:
        results.append(
            sync_piece(db, piece=piece, client=client, cycle=cycle, databases=db_helper)
        )

    ok = sum(1 for r in results if r.ok)
    return CycleSyncResult(
        cycle_id=cycle.id,
        total=len(results),
        ok=ok,
        failed=len(results) - ok,
        pieces=results,
    )
