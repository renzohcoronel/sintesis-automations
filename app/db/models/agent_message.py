"""Modelo AgentMessage: traza de input/output entre agentes para timeline + auditoría."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.agent_run import AgentRun


class AgentMessage(Base):
    __tablename__ = "agent_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    agent_run_id: Mapped[int] = mapped_column(ForeignKey("agent_runs.id"), index=True)
    sequence_number: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(10))  # "input" | "output"
    agent_name: Mapped[str] = mapped_column(String(64))

    # Shape: {"system": str, "user": str, "response": str, "model": str, "finish_reason"?: str}
    content: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    tokens_in: Mapped[int | None] = mapped_column(Integer, default=None)
    tokens_out: Mapped[int | None] = mapped_column(Integer, default=None)
    cost_usd: Mapped[float | None] = mapped_column(Float, default=None)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    run: Mapped[AgentRun] = relationship(back_populates="messages")
