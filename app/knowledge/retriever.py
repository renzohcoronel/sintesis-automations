"""Retrieval semántico desde LanceDB."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import lancedb

from app.config import settings
from app.core.exceptions import ClientNotFoundError
from app.knowledge.embeddings import embed_text
from app.knowledge.vault_indexer import _table_list, _table_name


@dataclass
class VaultChunk:
    chunk_id: str
    section: str
    content: str
    score: float


def _connect() -> lancedb.DBConnection:
    path = Path(settings.LANCEDB_PATH)
    path.mkdir(parents=True, exist_ok=True)
    return lancedb.connect(str(path))


def retrieve_from_vault(client_slug: str, query: str, top_k: int = 3) -> list[VaultChunk]:
    """Devuelve los top_k chunks más relevantes del Brand Vault del cliente."""
    table_name = _table_name(client_slug)
    db = _connect()
    if table_name not in _table_list(db):
        raise ClientNotFoundError(f"{client_slug} (Brand Vault no indexado)")
    table = db.open_table(table_name)
    vector = embed_text(query)
    rows = table.search(vector).limit(top_k).to_list()
    chunks: list[VaultChunk] = []
    for row in rows:
        distance = float(row.get("_distance", 0.0))
        score = max(0.0, 1.0 - distance)  # convertir distancia a similitud aproximada
        chunks.append(
            VaultChunk(
                chunk_id=str(row.get("chunk_id", "")),
                section=str(row.get("section", "")),
                content=str(row.get("content", "")),
                score=score,
            )
        )
    return chunks
