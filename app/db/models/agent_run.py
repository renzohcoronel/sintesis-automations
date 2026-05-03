"""Modelo AgentRun: handle público de cada ejecución del Workflow Agno.

El detalle del workflow run (steps, mensajes, métricas por step) lo persiste
Agno en sus propias tablas (DB configurada vía `AGNO_DATABASE_URL`,
desacoplada de la DB principal). Este row es el
"identificador estable" que la UI usa para polling, listado y triggers.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.client import Client


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    agent_name: Mapped[str] = mapped_column(String(100), index=True)
    client_id: Mapped[int | None] = mapped_column(
        ForeignKey("clients.id"), index=True, default=None
    )
    status: Mapped[str] = mapped_column(String(20))
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    input_hash: Mapped[str] = mapped_column(String(64))
    output_hash: Mapped[str | None] = mapped_column(String(64), default=None)
    error_message: Mapped[str | None] = mapped_column(Text, default=None)
    tokens_used: Mapped[int | None] = mapped_column(Integer, default=None)
    cost_usd: Mapped[float | None] = mapped_column(Float, default=None)
    # MutableDict para que mutaciones in-place (e.g. `run.metadata_json["k"] = v`)
    # disparen change-tracking sin requerir flag_modified() en cada caller.
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        MutableDict.as_mutable(JSON), default=dict
    )

    client: Mapped[Client | None] = relationship(back_populates="runs")
