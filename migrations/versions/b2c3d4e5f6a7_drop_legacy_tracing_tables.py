"""drop_legacy_tracing_tables

El `RunContext` hand-rolled (`run_steps` + `agent_messages`) se reemplaza por
el tracing nativo de Agno (`SqliteDb` configurado en `content_workflow.py`).
Esta migración:
- Dropea `run_steps` y `agent_messages` (incluyendo sus índices).
- Borra los rows de `prompts` huérfanos (`content/strategy_coordinator.md`,
  `content/grid_planner.md`) y sus `prompt_versions`. El primer prompt ya no
  se usa (el coordinator es procedural y ahora un Workflow Agno; ya no
  cargamos su .md). El segundo lo reemplaza `content/calendarizer.md` que
  se importa fresh desde disco vía `seed_prompts_if_empty`.

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-05-02 22:30:00.000000

"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'b2c3d4e5f6a7'
down_revision: str | None = 'a1b2c3d4e5f6'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Drop run_steps + indices.
    with op.batch_alter_table('run_steps', schema=None) as batch_op:
        batch_op.drop_index('ix_run_steps_run_id')
        batch_op.drop_index('ix_run_steps_parent_step_id')
    op.drop_table('run_steps')

    # Drop agent_messages + indices.
    with op.batch_alter_table('agent_messages', schema=None) as batch_op:
        batch_op.drop_index('ix_agent_messages_agent_run_id')
        batch_op.drop_index('ix_agent_messages_run_step_id')
    op.drop_table('agent_messages')

    # Limpiar rows huérfanos en `prompts` y `prompt_versions`. Los nuevos
    # prompts (`content/calendarizer.md`, `context_analyst.md`, `ideator.md`)
    # los importa `seed_prompts_if_empty()` al próximo arranque — desde Fase 3
    # esa función es aditiva (importa todo `.md` de disco que aún no esté en DB).
    op.execute(
        sa.text(
            "DELETE FROM prompt_versions WHERE name IN "
            "('content/strategy_coordinator.md', 'content/grid_planner.md')"
        )
    )
    op.execute(
        sa.text(
            "DELETE FROM prompts WHERE name IN "
            "('content/strategy_coordinator.md', 'content/grid_planner.md')"
        )
    )


def downgrade() -> None:
    op.create_table(
        'agent_messages',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('agent_run_id', sa.Integer(), nullable=False),
        sa.Column('run_step_id', sa.Integer(), nullable=True),
        sa.Column('agent_name', sa.String(length=100), nullable=False),
        sa.Column('role', sa.String(length=20), nullable=False),
        sa.Column('content', sa.JSON(), nullable=False),
        sa.Column('sequence_number', sa.Integer(), nullable=False),
        sa.Column('tokens_in', sa.Integer(), nullable=True),
        sa.Column('tokens_out', sa.Integer(), nullable=True),
        sa.Column('cost_usd', sa.Float(), nullable=True),
        sa.Column(
            'created_at',
            sa.DateTime(),
            server_default=sa.text('(CURRENT_TIMESTAMP)'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(['agent_run_id'], ['agent_runs.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('agent_messages', schema=None) as batch_op:
        batch_op.create_index('ix_agent_messages_agent_run_id', ['agent_run_id'], unique=False)
        batch_op.create_index('ix_agent_messages_run_step_id', ['run_step_id'], unique=False)

    op.create_table(
        'run_steps',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('run_id', sa.Integer(), nullable=False),
        sa.Column('parent_step_id', sa.Integer(), nullable=True),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('kind', sa.String(length=30), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('started_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.Column('payload_json', sa.JSON(), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['run_id'], ['agent_runs.id']),
        sa.ForeignKeyConstraint(['parent_step_id'], ['run_steps.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('run_steps', schema=None) as batch_op:
        batch_op.create_index('ix_run_steps_run_id', ['run_id'], unique=False)
        batch_op.create_index('ix_run_steps_parent_step_id', ['parent_step_id'], unique=False)


