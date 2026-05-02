"""Type aliases compartidos."""

from __future__ import annotations

from typing import Literal

Platform = Literal["instagram", "facebook", "linkedin", "tiktok", "youtube", "x"]
Pillar = Literal["educativo", "venta", "comunidad", "autoridad"]
ContentFormat = Literal["post", "reel", "story", "carrusel", "live"]
Severity = Literal["low", "medium", "high"]
Priority = Literal["high", "medium", "low"]
PieceStatus = Literal[
    "borrador_ia",
    "en_revision",
    "aprobado",
    "aprobado_con_override",
    "programado",
    "publicado",
    "requiere_revision_manual",
]
RunStatus = Literal["running", "success", "failed"]
