"""Modelo ServicePlan: contrato comercial que dicta plataformas + formatos +
cantidades **mensuales**.

Cada cliente tiene un plan asignado. El plan es la única fuente de verdad de
qué se publica donde — `format_mix` es una matriz mensual `{plataforma:
{formato: monthly_count}}`. Cada ciclo quincenal del workflow lo reparte
con `monthly_to_biweekly_format_mix` (días 1-15 → ceil/2, días 16+ → floor/2),
así que la suma de las dos quincenas del mes coincide con el contrato mensual.

`includes_copy` controla si el flujo corre el Copy Generator o entrega solo
la grilla calendarizada.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.client import Client


class ServicePlan(Base):
    __tablename__ = "service_plans"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    # `{platform: {format: count}}` con counts > 0. Las claves outer/inner se
    # validan en Pydantic contra `Platform` y `ContentFormat`.
    format_mix: Mapped[dict[str, dict[str, int]]] = mapped_column(JSON, default=dict)
    includes_copy: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    clients: Mapped[list[Client]] = relationship(back_populates="service_plan")
