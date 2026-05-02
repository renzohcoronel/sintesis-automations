"""Seed de datos sintéticos para desarrollo. Inserta cliente Nike + OKRs."""

from __future__ import annotations

from app.db.models.okr import OKR
from app.db.repositories import client_repo
from app.db.session import SessionLocal
from app.schemas.client import ClientCreate

PLATFORMS = ["instagram", "facebook"]


def seed() -> None:
    db = SessionLocal()
    try:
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
                active_platforms=PLATFORMS,
                pillars={"educativo": 0.4, "venta": 0.3, "comunidad": 0.2, "autoridad": 0.1},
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
