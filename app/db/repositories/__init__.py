"""Repositorios CRUD por dominio."""

from app.db.repositories import (
    agent_run_repo,
    app_settings_repo,
    brand_vault_edit_repo,
    brand_vault_repo,
    client_repo,
    content_piece_repo,
    prompt_repo,
    service_plan_repo,
)

__all__ = [
    "agent_run_repo",
    "app_settings_repo",
    "brand_vault_edit_repo",
    "brand_vault_repo",
    "client_repo",
    "content_piece_repo",
    "prompt_repo",
    "service_plan_repo",
]
