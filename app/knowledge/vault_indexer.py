"""Indexación de Brand Vault Markdown → LanceDB.

Estrategia:
1. Parsear Markdown con `brand_vault_parser` (recibe contenido desde DB).
2. Tomar las secciones narrativas y, si son largas, dividirlas en sub-chunks
   por bloque de párrafos (separados por línea en blanco) sin partir oraciones.
3. Generar embeddings (módulo `embeddings`) y persistir en LanceDB.

Idempotencia: cada re-indexación reemplaza la tabla del cliente — `_overwrite_table`.

El contenido del Brand Vault viene siempre desde la tabla `brand_vaults` en
SQLite (source-of-truth). Los `.md` en disco son ficción versionada usada
solo en el seed inicial.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import lancedb

from app.config import settings
from app.core.logging import get_logger
from app.knowledge.brand_vault_parser import BrandVault, parse_brand_vault
from app.knowledge.embeddings import EMBEDDING_DIM, embed_text

logger = get_logger(__name__)

_MAX_CHUNK_CHARS = 1200
_NARRATIVE_SECTIONS = (
    "identity",
    "voice_tone",
    "user_persona",
    "pillars",
    "okrs",
)

# Encabezados humanos por sección — se prependen al chunk para que el embedding
# capture la categoría aunque el cuerpo no la repita.
_SECTION_HEADERS = {
    "identity": "Identidad de marca, sector, misión, visión, valores, propuesta de valor",
    "voice_tone": "Voz y tono de marca, personalidad, formalidad, palabras permitidas y prohibidas",
    "user_persona": "User persona, audiencia objetivo, edad, ubicación, pain points y aspiraciones",
    "pillars": "Pilares de contenido y porcentajes de distribución",
    "okrs": "Objetivos OKR del trimestre",
}


def _chunk_section(section_name: str, text: str) -> list[str]:
    """Divide la sección por párrafos respetando un máximo de chars por chunk."""
    if not text.strip():
        return []
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if not current:
            current = paragraph
            continue
        if len(current) + 2 + len(paragraph) <= _MAX_CHUNK_CHARS:
            current = f"{current}\n\n{paragraph}"
        else:
            chunks.append(current)
            current = paragraph
    if current:
        chunks.append(current)
    return chunks or [text.strip()]


def _table_name(client_slug: str) -> str:
    safe = client_slug.lower().replace("-", "_")
    return f"brand_vault_{safe}"


def _connect() -> lancedb.DBConnection:
    path = Path(settings.LANCEDB_PATH)
    path.mkdir(parents=True, exist_ok=True)
    return lancedb.connect(str(path))


def _table_list(db: lancedb.DBConnection) -> list[str]:
    """Devuelve los nombres de tablas como list[str]; abstrae cambios de API de lancedb."""
    raw = db.list_tables()
    tables = getattr(raw, "tables", None)
    if tables is not None:
        return list(tables)
    return list(raw)


def index_brand_vault(client_slug: str, content: str) -> int:
    """Indexa el Brand Vault del cliente desde su contenido markdown.

    `content` debe venir desde la tabla `brand_vaults` en SQLite (la
    source-of-truth). Devuelve la cantidad de chunks indexados.
    """
    vault: BrandVault = parse_brand_vault(content, client_slug)
    table_name = _table_name(client_slug)
    db = _connect()

    rows: list[dict[str, Any]] = []
    indexed_at = datetime.utcnow().isoformat()
    for section in _NARRATIVE_SECTIONS:
        text = vault.sections.get(section, "")
        header = _SECTION_HEADERS.get(section, section.replace("_", " "))
        for i, chunk in enumerate(_chunk_section(section, text)):
            embed_input = f"{header}\n\n{chunk}"
            rows.append(
                {
                    "chunk_id": f"{client_slug}:{section}:{i}",
                    "client_slug": client_slug,
                    "section": section,
                    "content": chunk,
                    "indexed_at": indexed_at,
                    "vector": embed_text(embed_input),
                }
            )

    if not rows:
        logger.warning("vault_index_empty", client=client_slug)
        return 0

    if table_name in _table_list(db):
        db.drop_table(table_name)
    db.create_table(table_name, data=rows)
    logger.info("vault_indexed", client=client_slug, chunks=len(rows))
    return len(rows)


def list_indexed_clients() -> list[str]:
    db = _connect()
    return [
        name.removeprefix("brand_vault_")
        for name in _table_list(db)
        if name.startswith("brand_vault_")
    ]


def get_embedding_dim() -> int:
    return EMBEDDING_DIM
