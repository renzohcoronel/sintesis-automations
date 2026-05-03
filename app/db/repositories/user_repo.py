"""Repositorio de User."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.models.user import User

logger = get_logger(__name__)


def get_by_id(db: Session, user_id: int) -> User | None:
    """Devuelve user o None. Tolera tabla `users` ausente (pre-migration)."""
    try:
        return db.get(User, user_id)
    except OperationalError as exc:
        logger.warning(
            "users_table_missing",
            user_id=user_id,
            reason="corré `alembic upgrade head`",
            error=str(exc),
        )
        db.rollback()
        return None


def get_by_email(db: Session, email: str) -> User | None:
    return db.execute(
        select(User).where(User.email == email)
    ).scalar_one_or_none()


def list_all(db: Session) -> list[User]:
    return list(db.execute(select(User).order_by(User.email)).scalars())


def create(
    db: Session,
    *,
    email: str,
    full_name: str,
    password_hash: str,
    is_active: bool = True,
) -> User:
    user = User(
        email=email,
        full_name=full_name,
        password_hash=password_hash,
        is_active=is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def update(
    db: Session,
    user: User,
    *,
    email: str,
    full_name: str,
    is_active: bool,
    password_hash: str | None = None,
) -> User:
    user.email = email
    user.full_name = full_name
    user.is_active = is_active
    if password_hash is not None:
        user.password_hash = password_hash
    db.commit()
    db.refresh(user)
    return user


def set_active(db: Session, user: User, *, is_active: bool) -> User:
    user.is_active = is_active
    db.commit()
    db.refresh(user)
    return user


def update_last_login(db: Session, user: User) -> User:
    user.last_login_at = datetime.utcnow()
    db.commit()
    db.refresh(user)
    return user
