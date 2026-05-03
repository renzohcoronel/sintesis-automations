"""refresh_copy_prompts

Limpia el row antiguo de `content/copy_generator.md` para que `seed_prompts_if_empty`
(aditiva desde Fase 3) lo re-importe desde disco con el contenido nuevo
(modo retry single-piece). El nuevo `content/copy_batch_generator.md` no
existe en DB todavía — la seed aditiva lo va a importar también.

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-05-03 18:00:00.000000

"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'c3d4e5f6a7b8'
down_revision: str | None = 'b2c3d4e5f6a7'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "DELETE FROM prompt_versions WHERE name = 'content/copy_generator.md'"
        )
    )
    op.execute(
        sa.text("DELETE FROM prompts WHERE name = 'content/copy_generator.md'")
    )


def downgrade() -> None:
    # No-op: el contenido viejo no se preserva. Si se hace downgrade, la seed
    # aditiva al próximo arranque va a importar lo que haya en disco — que es
    # el contenido nuevo. La diferencia con el contenido pre-Fase 3 no se
    # auto-restaura (no hay snapshot del prompt viejo).
    pass
