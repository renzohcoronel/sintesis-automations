"""Repositorio de Prompt + PromptVersion."""

from __future__ import annotations

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.db.models.prompt import Prompt, PromptVersion


def get_by_name(db: Session, name: str) -> Prompt | None:
    return db.get(Prompt, name)


def list_all(db: Session) -> list[Prompt]:
    stmt = select(Prompt).order_by(Prompt.name)
    return list(db.execute(stmt).scalars())


def upsert(
    db: Session,
    *,
    name: str,
    content: str,
    edited_by: str | None = None,
) -> Prompt:
    """Inserta o actualiza un prompt. Cada update crea una row en prompt_versions."""
    existing = db.get(Prompt, name)
    if existing is None:
        prompt = Prompt(name=name, content=content, version=1)
        db.add(prompt)
        db.flush()
        history = PromptVersion(
            name=name, version=1, content=content, edited_by=edited_by
        )
        db.add(history)
        db.commit()
        db.refresh(prompt)
        return prompt

    existing.version += 1
    existing.content = content
    history = PromptVersion(
        name=name,
        version=existing.version,
        content=content,
        edited_by=edited_by,
    )
    db.add(history)
    db.commit()
    db.refresh(existing)
    return existing


def list_versions(
    db: Session, name: str, *, limit: int = 20, offset: int = 0
) -> list[PromptVersion]:
    stmt = (
        select(PromptVersion)
        .where(PromptVersion.name == name)
        .order_by(desc(PromptVersion.version))
        .offset(offset)
        .limit(limit)
    )
    return list(db.execute(stmt).scalars())


def count_versions(db: Session, name: str) -> int:
    return int(
        db.execute(
            select(func.count(PromptVersion.id)).where(PromptVersion.name == name)
        ).scalar_one()
    )


def count(db: Session) -> int:
    return int(db.execute(select(func.count(Prompt.name))).scalar_one())
