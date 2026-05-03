"""add_app_settings

Tabla KV plana (`name` PK, `value` text, `updated_at`) para configuración
runtime editable desde la UI (F2.R1/R7: API key + modelo). Sin tabla de
history — la rotación de la key no necesita audit log.

Revision ID: 8e1fb27c4a51
Revises: 3fc0b6d7eb50
Create Date: 2026-05-02 19:00:00.000000

"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '8e1fb27c4a51'
down_revision: str | None = '3fc0b6d7eb50'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'app_settings',
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('value', sa.Text(), nullable=False, server_default=''),
        sa.Column(
            'updated_at',
            sa.DateTime(),
            server_default=sa.text('(CURRENT_TIMESTAMP)'),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint('name'),
    )


def downgrade() -> None:
    op.drop_table('app_settings')
