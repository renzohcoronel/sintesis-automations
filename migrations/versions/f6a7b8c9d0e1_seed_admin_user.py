"""seed_admin_user

Inserta un usuario por defecto `admin@admin.com / admin` para destrabar el
primer login en una instalación fresca. Solo corre si la tabla `users` está
vacía — cualquier instalación que ya tenga usuarios (creados via
`scripts/create_user.py` o desde la UI) no es tocada.

El password "admin" es deliberadamente débil; el flujo `/me/password` exige
min 8 chars al cambiarlo, así que la primera rotación lo endurece.

Revision ID: f6a7b8c9d0e1
Revises: e1f2c3a4b5d6
Create Date: 2026-05-03 21:00:00.000000

"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.security import hash_password

revision: str = 'f6a7b8c9d0e1'
down_revision: str | None = 'e1f2c3a4b5d6'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


SEED_EMAIL = "admin@admin.com"
SEED_PASSWORD = "admin"
SEED_FULL_NAME = "Admin"


def upgrade() -> None:
    bind = op.get_bind()
    existing = bind.execute(sa.text("SELECT count(*) FROM users")).scalar_one()
    if int(existing) > 0:
        return
    bind.execute(
        sa.text(
            "INSERT INTO users (email, password_hash, full_name, is_active) "
            "VALUES (:email, :password_hash, :full_name, 1)"
        ),
        {
            "email": SEED_EMAIL,
            "password_hash": hash_password(SEED_PASSWORD),
            "full_name": SEED_FULL_NAME,
        },
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM users WHERE email = :email"),
        {"email": SEED_EMAIL},
    )
