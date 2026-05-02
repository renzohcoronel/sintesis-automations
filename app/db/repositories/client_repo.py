"""Repositorio de Clients."""

from __future__ import annotations

from typing import Any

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


def list_all(db: Session) -> list[Client]:
    stmt = select(Client).order_by(Client.slug)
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


def update(
    db: Session,
    client: Client,
    *,
    name: str,
    notion_page_id: str,
    active_platforms: list[str],
    pillars: dict[str, Any],
) -> Client:
    """Edita los campos mutables (slug es inmutable: cambia el path en disk del brand vault)."""
    client.name = name
    client.notion_page_id = notion_page_id
    client.active_platforms = list(active_platforms)
    client.pillars = dict(pillars)
    db.commit()
    db.refresh(client)
    return client


def set_active(db: Session, client: Client, *, is_active: bool) -> Client:
    client.is_active = is_active
    db.commit()
    db.refresh(client)
    return client
