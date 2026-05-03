"""Modelo AppSettings: KV plano para configuración runtime.

Source-of-truth para credenciales de LLM y selección de provider/modelo.
Sin fallback al env: si la row no existe o está vacía, el provider está
sin configurar y los runs fallan con `ConfigurationError` antes del primer
arun. Cubre `{anthropic,openai,openrouter}_api_key`, `default_provider`,
`default_model`. No tiene tabla `_versions` — la rotación de la API key no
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
