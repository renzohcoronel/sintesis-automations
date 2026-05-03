"""Helpers de hashing de password con passlib + bcrypt.

Wrap mínimo sobre `CryptContext` para que el resto del código no importe
passlib directo. `deprecated="auto"` deja la puerta abierta a sumar otro
scheme en el futuro y rehasher en el próximo login.
"""

from __future__ import annotations

from typing import cast

from passlib.context import CryptContext

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(plain: str) -> str:
    return cast(str, _pwd_context.hash(plain))


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return cast(bool, _pwd_context.verify(plain, hashed))
    except ValueError:
        return False
