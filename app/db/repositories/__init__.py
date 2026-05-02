"""Repositorios CRUD por dominio."""

from app.db.repositories import (
    agent_message_repo,
    agent_run_repo,
    brand_vault_edit_repo,
    client_repo,
    content_piece_repo,
    prompt_repo,
)

__all__ = [
    "agent_message_repo",
    "agent_run_repo",
    "brand_vault_edit_repo",
    "client_repo",
    "content_piece_repo",
    "prompt_repo",
]
