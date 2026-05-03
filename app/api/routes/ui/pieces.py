"""Detalle de pieza: render base + handlers HITL (override + edit)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.deps import get_db, templates
from app.core.logging import get_logger
from app.db.models.client import Client
from app.db.models.content_cycle import ContentCycle
from app.db.models.content_piece import ContentPiece
from app.db.repositories import client_repo, content_piece_repo
from app.knowledge.brand_vault_loader import load_brand_rules
from app.knowledge.brand_vault_parser import BrandRules
from app.schemas.content_piece import ContentPiece as ContentPieceSchema
from app.schemas.piece_actions import EditRequest, OverrideRequest
from app.validators.brand_compliance import validate_brand_compliance
from app.validators.format_validator import validate_format
from app.validators.rules_hash import compute_rules_hash

logger = get_logger(__name__)
router = APIRouter()


def _load_piece_or_404(
    db: Session, piece_id: int
) -> tuple[ContentPiece, ContentCycle, Client | None]:
    piece = content_piece_repo.get_by_id(db, piece_id)
    if piece is None:
        raise HTTPException(status_code=404, detail=f"Piece {piece_id} no encontrada")
    cycle = db.get(ContentCycle, piece.cycle_id)
    if cycle is None:
        raise HTTPException(status_code=404, detail="Cycle huérfano")
    client = client_repo.get_by_id(db, cycle.client_id)
    return piece, cycle, client


def _load_brand_rules(db: Session, client: Client) -> BrandRules:
    """Lee las reglas duras del Brand Vault desde DB (source-of-truth)."""
    return load_brand_rules(db, client_id=client.id, client_slug=client.slug)


def _rules_hash_drift(db: Session, piece: ContentPiece, client: Client | None) -> bool:
    """True si las reglas actuales difieren del hash persistido al validar/aprobar."""
    if not piece.validators_rules_hash or client is None:
        return False
    current = compute_rules_hash(_load_brand_rules(db, client), piece.platform)
    return current != piece.validators_rules_hash


def _render_detail(
    db: Session,
    request: Request,
    piece: ContentPiece,
    cycle: ContentCycle,
    client: Client | None,
    *,
    edit_values: dict[str, object] | None = None,
    edit_error: str | None = None,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="pieces/detail.html",
        context={
            "current_client": client,
            "cycle": cycle,
            "piece": piece,
            "edit_values": edit_values,
            "edit_error": edit_error,
            "rules_hash_drift": _rules_hash_drift(db, piece, client),
        },
    )


def _parse_hashtags(raw: str) -> list[str]:
    return [tag.strip() for tag in raw.split(",") if tag.strip()]


@router.get("/pieces/{piece_id}", response_class=HTMLResponse)
def piece_detail(
    piece_id: int, request: Request, db: Session = Depends(get_db)
) -> HTMLResponse:
    piece, cycle, client = _load_piece_or_404(db, piece_id)
    return _render_detail(db, request, piece, cycle, client)


@router.post("/pieces/{piece_id}/approve-override", response_class=HTMLResponse)
def approve_override(
    piece_id: int,
    request: Request,
    reason: str = Form(...),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    piece, cycle, client = _load_piece_or_404(db, piece_id)
    if piece.status != "requiere_revision_manual":
        raise HTTPException(
            status_code=409,
            detail=(
                f"La pieza está en status '{piece.status}', solo se aprueba con "
                "override desde 'requiere_revision_manual'"
            ),
        )
    try:
        validated = OverrideRequest(reason=reason)
    except ValidationError as exc:
        return _render_detail(
            db,
            request,
            piece,
            cycle,
            client,
            edit_error=f"Razón inválida: {_first_error_message(exc)}",
        )

    if client is None:
        raise HTTPException(status_code=404, detail="Cliente del cycle no existe")
    current_hash = compute_rules_hash(_load_brand_rules(db, client), piece.platform)
    updated = content_piece_repo.approve_with_override(
        db,
        piece_id,
        reason=validated.reason,
        current_violations=list(piece.violations or []),
        validators_rules_hash=current_hash,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Piece {piece_id} no encontrada")
    logger.info(
        "piece_approved_with_override",
        piece_id=piece_id,
        cycle_id=cycle.id,
        client_slug=client.slug if client else None,
        reason_length=len(validated.reason),
    )
    return _render_detail(db, request, updated, cycle, client)


@router.post("/pieces/{piece_id}/edit", response_class=HTMLResponse)
def edit_piece(
    piece_id: int,
    request: Request,
    copy: str = Form(""),
    cta: str = Form(""),
    hashtags: str = Form(""),
    design_notes: str = Form(""),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    piece, cycle, client = _load_piece_or_404(db, piece_id)
    if piece.status != "requiere_revision_manual":
        raise HTTPException(
            status_code=409,
            detail=(
                f"La pieza está en status '{piece.status}', solo se edita desde "
                "'requiere_revision_manual'"
            ),
        )
    parsed_hashtags = _parse_hashtags(hashtags)
    edit_values: dict[str, object] = {
        "copy": copy,
        "cta": cta,
        "hashtags": ", ".join(parsed_hashtags),
        "design_notes": design_notes,
    }
    try:
        validated = EditRequest(
            copy=copy or None,
            cta=cta or None,
            hashtags=parsed_hashtags,
            design_notes=design_notes or None,
        )
    except ValidationError as exc:
        return _render_detail(
            db,
            request,
            piece,
            cycle,
            client,
            edit_values=edit_values,
            edit_error=_first_error_message(exc),
        )

    if client is None:
        raise HTTPException(status_code=404, detail="Cliente del cycle no existe")

    candidate = ContentPieceSchema(
        date=piece.date,
        platform=piece.platform,
        pillar=piece.pillar,
        format=piece.format,
        theme=piece.theme,
        title=piece.title,
        copy=validated.copy,
        cta=validated.cta,
        hashtags=list(validated.hashtags),
        design_notes=validated.design_notes,
    )
    brand_rules = _load_brand_rules(db, client)
    brand_violations = validate_brand_compliance(candidate, brand_rules).violations
    format_violations = validate_format(candidate, client_slug=client.slug).violations
    new_violations = brand_violations + format_violations
    new_status = "borrador_ia" if not new_violations else "requiere_revision_manual"
    new_rules_hash = compute_rules_hash(brand_rules, piece.platform)

    updated = content_piece_repo.update_fields_and_revalidate(
        db,
        piece_id,
        copy=validated.copy,
        cta=validated.cta,
        hashtags=list(validated.hashtags),
        design_notes=validated.design_notes,
        new_violations=new_violations,
        new_status=new_status,
        validators_rules_hash=new_rules_hash,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Piece {piece_id} no encontrada")

    logger.info(
        "piece_edited_and_revalidated",
        piece_id=piece_id,
        cycle_id=cycle.id,
        client_slug=client.slug,
        new_status=new_status,
        violations_count=len(new_violations),
    )

    if new_status == "borrador_ia":
        # Pieza limpia: re-render sin form de edit. Las violaciones quedan vacías.
        return _render_detail(db, request, updated, cycle, client)

    # Sigue fallando: re-render con form pre-llenado para reintento.
    return _render_detail(
        db,
        request,
        updated,
        cycle,
        client,
        edit_values=edit_values,
        edit_error=(
            f"La pieza sigue con {len(new_violations)} violaciones; ajustá el "
            "contenido o aprobá con override."
        ),
    )


def _first_error_message(exc: ValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "validación falló"
    first = errors[0]
    loc = ".".join(str(p) for p in first.get("loc", ()))
    msg = first.get("msg", "valor inválido")
    return f"{loc}: {msg}" if loc else msg
