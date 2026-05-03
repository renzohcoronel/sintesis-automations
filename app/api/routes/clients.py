"""CRUD básico de clientes desde la API."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core.exceptions import ClientNotFoundError
from app.db.repositories import client_repo
from app.schemas.client import ClientCreate, ClientRead

router = APIRouter(dependencies=[Depends(get_current_user)])


@router.get("/", response_model=list[ClientRead])
def list_clients(active_only: bool = True, db: Session = Depends(get_db)) -> list[ClientRead]:
    rows = client_repo.list_active(db) if active_only else client_repo.list_active(db)
    return [ClientRead.model_validate(c) for c in rows]


@router.get("/{client_slug}", response_model=ClientRead)
def get_client(client_slug: str, db: Session = Depends(get_db)) -> ClientRead:
    client = client_repo.get_by_slug(db, client_slug)
    if client is None:
        raise HTTPException(status_code=404, detail=str(ClientNotFoundError(client_slug)))
    return ClientRead.model_validate(client)


@router.post("/", response_model=ClientRead, status_code=201)
def create_client(payload: ClientCreate, db: Session = Depends(get_db)) -> ClientRead:
    if client_repo.get_by_slug(db, payload.slug) is not None:
        raise HTTPException(status_code=409, detail=f"Client {payload.slug} ya existe")
    return ClientRead.model_validate(client_repo.create(db, payload))
