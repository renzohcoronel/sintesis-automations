"""Repositorio de ContentPiece: persistencia + acciones HITL."""

from __future__ import annotations

from datetime import date as date_type

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.content_piece import ContentPiece


def create(
    db: Session,
    *,
    cycle_id: int,
    date: date_type,
    platform: str,
    pillar: str,
    format: str,
    theme: str,
    title: str | None,
    copy: str | None,
    cta: str | None,
    hashtags: list[str],
    design_notes: str | None,
    status: str,
    violations: list[str],
    validators_rules_hash: str | None = None,
) -> ContentPiece:
    piece = ContentPiece(
        cycle_id=cycle_id,
        date=date,
        platform=platform,
        pillar=pillar,
        format=format,
        theme=theme,
        title=title,
        copy=copy,
        cta=cta,
        hashtags=list(hashtags),
        design_notes=design_notes,
        status=status,
        violations=list(violations),
        validators_rules_hash=validators_rules_hash,
    )
    db.add(piece)
    db.commit()
    db.refresh(piece)
    return piece


def get_by_id(db: Session, piece_id: int) -> ContentPiece | None:
    return db.get(ContentPiece, piece_id)


def get_by_cycle(db: Session, cycle_id: int) -> list[ContentPiece]:
    stmt = (
        select(ContentPiece)
        .where(ContentPiece.cycle_id == cycle_id)
        .order_by(ContentPiece.date, ContentPiece.id)
    )
    return list(db.execute(stmt).scalars())


def get_by_cycle_paginated(
    db: Session, cycle_id: int, *, offset: int, limit: int
) -> list[ContentPiece]:
    stmt = (
        select(ContentPiece)
        .where(ContentPiece.cycle_id == cycle_id)
        .order_by(ContentPiece.date, ContentPiece.id)
        .offset(offset)
        .limit(limit)
    )
    return list(db.execute(stmt).scalars())


def count_by_cycle(db: Session, cycle_id: int) -> int:
    return int(
        db.execute(
            select(func.count(ContentPiece.id)).where(
                ContentPiece.cycle_id == cycle_id
            )
        ).scalar_one()
    )


def approve_with_override(
    db: Session,
    piece_id: int,
    *,
    reason: str,
    current_violations: list[str],
    validators_rules_hash: str | None = None,
) -> ContentPiece | None:
    piece = db.get(ContentPiece, piece_id)
    if piece is None:
        return None
    piece.status = "aprobado_con_override"
    piece.manual_override_reason = reason
    piece.overridden_violations = list(current_violations)
    if validators_rules_hash is not None:
        piece.validators_rules_hash = validators_rules_hash
    db.commit()
    db.refresh(piece)
    return piece


def update_fields_and_revalidate(
    db: Session,
    piece_id: int,
    *,
    copy: str | None,
    cta: str | None,
    hashtags: list[str],
    design_notes: str | None,
    new_violations: list[str],
    new_status: str,
    validators_rules_hash: str | None = None,
) -> ContentPiece | None:
    piece = db.get(ContentPiece, piece_id)
    if piece is None:
        return None
    piece.copy = copy
    piece.cta = cta
    piece.hashtags = list(hashtags)
    piece.design_notes = design_notes
    piece.violations = list(new_violations)
    piece.status = new_status
    if validators_rules_hash is not None:
        piece.validators_rules_hash = validators_rules_hash
    db.commit()
    db.refresh(piece)
    return piece
