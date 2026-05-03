"""Seed de datos sintéticos para desarrollo. Inserta plan default + cliente Nike + OKRs."""

from __future__ import annotations

from app.db.models.okr import OKR
from app.db.repositories import client_repo, service_plan_repo
from app.db.session import SessionLocal
from app.schemas.client import ClientCreate
from app.schemas.service_plan import ServicePlanCreate

DEFAULT_PLAN_SLUG = "standard-meta"
DEFAULT_FORMAT_MIX = {
    "instagram": {"reel": 4, "carrusel": 4, "story": 4, "post": 2},
    "facebook": {"post": 4, "reel": 2},
}


def seed() -> None:
    db = SessionLocal()
    try:
        plan = service_plan_repo.get_by_slug(db, DEFAULT_PLAN_SLUG)
        if plan is None:
            plan = service_plan_repo.create(
                db,
                ServicePlanCreate(
                    slug=DEFAULT_PLAN_SLUG,
                    name="Standard Meta",
                    format_mix=DEFAULT_FORMAT_MIX,
                    includes_copy=True,
                    is_active=True,
                ),
            )
            print(f"Creado service plan {plan.slug} (id={plan.id}).")
        else:
            print(f"Plan {plan.slug} ya existe (id={plan.id}); skipping.")

        existing = client_repo.get_by_slug(db, "nike")
        if existing is not None:
            print(f"Cliente nike ya existe (id={existing.id}); skipping.")
            return
        client = client_repo.create(
            db,
            ClientCreate(
                slug="nike",
                name="Nike",
                notion_page_id="seed-page-id",
                is_active=True,
                service_plan_id=plan.id,
            ),
        )
        okrs = [
            OKR(
                client_id=client.id,
                objective="Crecer awareness Q2",
                key_result="Alcanzar 1M reach mensual",
                target_value=1_000_000,
                current_value=720_000,
                unit="reach",
                quarter="2026-Q2",
            ),
            OKR(
                client_id=client.id,
                objective="Generar leads cualificados",
                key_result="800 leads validados",
                target_value=800,
                current_value=320,
                unit="leads",
                quarter="2026-Q2",
            ),
            OKR(
                client_id=client.id,
                objective="Mejorar ER en orgánico",
                key_result="Engagement Rate > 4.5%",
                target_value=4.5,
                current_value=3.7,
                unit="%",
                quarter="2026-Q2",
            ),
        ]
        db.add_all(okrs)
        db.commit()
        print(f"Creado cliente nike (id={client.id}) con {len(okrs)} OKRs.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
