"""add_service_plans_and_drop_legacy_client_columns

Introduces `service_plans` (catálogo de contratos comerciales) y elimina
`clients.pillars` + `clients.active_platforms`. Las plataformas y la
distribución de formatos pasan a ser propiedad del plan: matriz
`{platform: {format: count}}` en `service_plans.format_mix`.

La migración crea un plan `legacy-default` con IG+FB y un mix razonable
para que los clientes existentes (si los hay) puedan asignarse antes de
volver `clients.service_plan_id` NOT NULL.

Revision ID: a1b2c3d4e5f6
Revises: 8c0775c07771
Create Date: 2026-05-02 21:00:00.000000

"""
from __future__ import annotations

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'a1b2c3d4e5f6'
down_revision: str | None = '8c0775c07771'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_LEGACY_DEFAULT_FORMAT_MIX = {
    "instagram": {"reel": 4, "carrusel": 4, "story": 4, "post": 2},
    "facebook": {"post": 4, "reel": 2},
}


def upgrade() -> None:
    op.create_table(
        'service_plans',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('slug', sa.String(length=50), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('format_mix', sa.JSON(), nullable=False),
        sa.Column('includes_copy', sa.Boolean(), nullable=False, server_default=sa.text('1')),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('1')),
        sa.Column(
            'created_at',
            sa.DateTime(),
            server_default=sa.text('(CURRENT_TIMESTAMP)'),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('service_plans', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_service_plans_slug'), ['slug'], unique=True)

    # Plan default — destino de los clientes pre-existentes.
    op.execute(
        sa.text(
            "INSERT INTO service_plans (slug, name, format_mix, includes_copy, is_active) "
            "VALUES (:slug, :name, :format_mix, 1, 1)"
        ).bindparams(
            slug='legacy-default',
            name='Legacy Default',
            format_mix=json.dumps(_LEGACY_DEFAULT_FORMAT_MIX),
        )
    )

    # Clients: agregar service_plan_id nullable, backfill, luego NOT NULL +
    # drop de pillars y active_platforms en un solo batch_alter (SQLite-safe).
    with op.batch_alter_table('clients', schema=None) as batch_op:
        batch_op.add_column(sa.Column('service_plan_id', sa.Integer(), nullable=True))

    op.execute(
        sa.text(
            "UPDATE clients SET service_plan_id = "
            "(SELECT id FROM service_plans WHERE slug = 'legacy-default') "
            "WHERE service_plan_id IS NULL"
        )
    )

    with op.batch_alter_table('clients', schema=None) as batch_op:
        batch_op.alter_column('service_plan_id', existing_type=sa.Integer(), nullable=False)
        batch_op.create_foreign_key(
            'fk_clients_service_plan_id',
            'service_plans',
            ['service_plan_id'],
            ['id'],
        )
        batch_op.create_index(
            batch_op.f('ix_clients_service_plan_id'), ['service_plan_id'], unique=False
        )
        batch_op.drop_column('pillars')
        batch_op.drop_column('active_platforms')


def downgrade() -> None:
    with op.batch_alter_table('clients', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                'active_platforms',
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'[]'"),
            )
        )
        batch_op.add_column(
            sa.Column(
                'pillars',
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'{}'"),
            )
        )
        batch_op.drop_index(batch_op.f('ix_clients_service_plan_id'))
        batch_op.drop_constraint('fk_clients_service_plan_id', type_='foreignkey')
        batch_op.drop_column('service_plan_id')

    with op.batch_alter_table('service_plans', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_service_plans_slug'))
    op.drop_table('service_plans')
