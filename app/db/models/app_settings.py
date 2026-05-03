"""Modelo AppSettings: KV plano para configuración runtime.

Pensado para chequeos de configuración que sobreviven entre reinicios sin
forzar editar `.env`. Por ahora cubre `anthropic_api_key` y `default_model`
(F2.R1/R7); diseñado para extenderse a otras claves simples sin tablas
adicionales. No tiene tabla `_versions` — la rotación de la API key no
necesita audit log.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AppSettings(Base):
    __tablename__ = "app_settings"

    name: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
