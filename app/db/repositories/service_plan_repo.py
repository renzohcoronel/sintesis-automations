"""Repositorio de ServicePlan."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.service_plan import ServicePlan
from app.schemas.service_plan import ServicePlanCreate


def get_by_id(db: Session, plan_id: int) -> ServicePlan | None:
    return db.get(ServicePlan, plan_id)


def get_by_slug(db: Session, slug: str) -> ServicePlan | None:
    return db.execute(
        select(ServicePlan).where(ServicePlan.slug == slug)
    ).scalar_one_or_none()


def list_all(db: Session) -> list[ServicePlan]:
    return list(db.execute(select(ServicePlan).order_by(ServicePlan.slug)).scalars())


def list_active(db: Session) -> list[ServicePlan]:
    stmt = (
        select(ServicePlan)
        .where(ServicePlan.is_active.is_(True))
        .order_by(ServicePlan.slug)
    )
    return list(db.execute(stmt).scalars())


def create(db: Session, payload: ServicePlanCreate) -> ServicePlan:
    plan = ServicePlan(
        slug=payload.slug,
        name=payload.name,
        format_mix=dict(payload.format_mix),
        includes_copy=payload.includes_copy,
        is_active=payload.is_active,
    )
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return plan


def update(
    db: Session,
    plan: ServicePlan,
    *,
    name: str,
    format_mix: dict[str, dict[str, int]],
    includes_copy: bool,
    is_active: bool,
) -> ServicePlan:
    plan.name = name
    plan.format_mix = dict(format_mix)
    plan.includes_copy = includes_copy
    plan.is_active = is_active
    db.commit()
    db.refresh(plan)
    return plan


def count(db: Session) -> int:
    from sqlalchemy import func

    return int(db.execute(select(func.count(ServicePlan.id))).scalar_one())
