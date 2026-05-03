"""Modelo Client."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.agent_run import AgentRun
    from app.db.models.content_cycle import ContentCycle
    from app.db.models.okr import OKR
    from app.db.models.service_plan import ServicePlan


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    notion_page_id: Mapped[str] = mapped_column(String(100), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    service_plan_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("service_plans.id"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    service_plan: Mapped[ServicePlan] = relationship(back_populates="clients")
    okrs: Mapped[list[OKR]] = relationship(back_populates="client", cascade="all, delete-orphan")
    cycles: Mapped[list[ContentCycle]] = relationship(
        back_populates="client", cascade="all, delete-orphan"
    )
    runs: Mapped[list[AgentRun]] = relationship(back_populates="client")
