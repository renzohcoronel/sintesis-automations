"""Repositorio de Clients."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.client import Client
from app.schemas.client import ClientCreate


def get_by_slug(db: Session, slug: str) -> Client | None:
    return db.execute(select(Client).where(Client.slug == slug)).scalar_one_or_none()


def get_by_id(db: Session, client_id: int) -> Client | None:
    return db.get(Client, client_id)


def list_active(db: Session) -> list[Client]:
    stmt = select(Client).where(Client.is_active.is_(True)).order_by(Client.slug)
    return list(db.execute(stmt).scalars())


def create(db: Session, payload: ClientCreate) -> Client:
    client = Client(
        slug=payload.slug,
        name=payload.name,
        notion_page_id=payload.notion_page_id,
        is_active=payload.is_active,
        active_platforms=list(payload.active_platforms),
        pillars=dict(payload.pillars),
    )
    db.add(client)
    db.commit()
    db.refresh(client)
    return client
