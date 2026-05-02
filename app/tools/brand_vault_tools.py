"""Tools que el LLM puede invocar para consultar el Brand Vault."""

from __future__ import annotations

from app.core.logging import get_logger
from app.knowledge.retriever import retrieve_from_vault

logger = get_logger(__name__)


def get_brand_vault_context(
    client_slug: str, query: str, top_k: int = 3
) -> list[dict[str, str | float]]:
    """Recupera secciones relevantes del Brand Vault del cliente.

    Args:
        client_slug: identificador del cliente (ej: "nike").
        query: pregunta o tema sobre el que buscar contexto en el Brand Vault.
        top_k: cuántos chunks devolver. Default 3.

    Returns:
        Lista de objetos con `section`, `content`, `score`.
    """
    chunks = retrieve_from_vault(client_slug, query, top_k=top_k)
    return [
        {"section": c.section, "content": c.content, "score": float(c.score)}
        for c in chunks
    ]
