"""Pydantic schemas para User.

`UserCreate` requiere password (mínimo 8 chars). `UserUpdate` lo deja
opcional: vacío = no se toca el hash. `PasswordChange` se usa en el flow
self-service `/me/password` (incluye el current para verificación).
"""

from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=8, max_length=200)
    is_active: bool = True


class UserUpdate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    is_active: bool = True
    password: str | None = Field(default=None, max_length=200)

    def password_present(self) -> bool:
        return self.password is not None and self.password != ""


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)
