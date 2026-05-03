"""Bootstrap de un usuario desde CLI.

Resuelve el huevo y la gallina: como no hay signup público, el primer
usuario se crea con este script. Luego, cualquier usuario activo puede
crear/editar otros desde `/users` en la UI.

Uso:

    uv run python -m scripts.create_user --email me@x.com --full-name "Me"
    # prompt interactivo de password (oculto, doble check)

    uv run python -m scripts.create_user --email me@x.com --full-name "Me" --password secreto

Si el email ya existe en la tabla `users`, el script falla con exit code 1
sin tocar nada (idempotente).
"""

from __future__ import annotations

import argparse
import getpass
import sys

from app.core.security import hash_password
from app.db.repositories import user_repo
from app.db.session import SessionLocal

MIN_PASSWORD_LENGTH = 8


def _read_password_interactively() -> str | None:
    pwd = getpass.getpass("Password: ")
    confirm = getpass.getpass("Confirm:  ")
    if pwd != confirm:
        print("✗ Los passwords no coinciden.", file=sys.stderr)
        return None
    if len(pwd) < MIN_PASSWORD_LENGTH:
        print(
            f"✗ El password debe tener al menos {MIN_PASSWORD_LENGTH} caracteres.",
            file=sys.stderr,
        )
        return None
    return pwd


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Crea un usuario en la tabla `users`."
    )
    parser.add_argument("--email", required=True, help="email único del usuario")
    parser.add_argument("--full-name", required=True, help="nombre para mostrar")
    parser.add_argument(
        "--password",
        required=False,
        help="password en plano. Si se omite, se pide por stdin (oculto).",
    )
    parser.add_argument(
        "--inactive",
        action="store_true",
        help="crear el usuario con is_active=False (no podrá loguearse).",
    )
    args = parser.parse_args()

    email = args.email.strip().lower()
    full_name = args.full_name.strip()

    if args.password is not None:
        password = args.password
        if len(password) < MIN_PASSWORD_LENGTH:
            print(
                f"✗ El password debe tener al menos {MIN_PASSWORD_LENGTH} caracteres.",
                file=sys.stderr,
            )
            return 1
    else:
        pwd = _read_password_interactively()
        if pwd is None:
            return 1
        password = pwd

    db = SessionLocal()
    try:
        existing = user_repo.get_by_email(db, email)
        if existing is not None:
            print(
                f"⚠ Ya existe un usuario con email {email!r} "
                f"(id={existing.id}, active={existing.is_active}); skipping."
            )
            return 1

        user = user_repo.create(
            db,
            email=email,
            full_name=full_name,
            password_hash=hash_password(password),
            is_active=not args.inactive,
        )
        print(
            f"✓ Usuario creado: id={user.id} email={user.email} "
            f"active={user.is_active}"
        )
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
