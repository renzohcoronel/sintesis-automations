---
type: component
name: schemas
path: app/schemas
confidence: inferred
last_verified: 2026-05-02
depends_on: [components/core]
depended_by: [components/agents-content, components/api, components/db, components/services-notion, components/validators]
owners: []
tags: [pydantic, dto, validation, schemas]
---

## Purpose

Pydantic v2 DTOs that move between layers. Three concerns:

- **Client / OKR contracts** (`app/schemas/client.py`) — `ClientRead`, `ClientCreate`, `ClientUpdate` (`from_attributes` para ORM mapping en `Read`), `OKRRead`, `OKRCreate`, `OKRProgress`. `ClientCreate` exige `service_plan_id: int > 0`; las columnas legacy `active_platforms` / `pillars` y la lista `ALLOWED_PLATFORMS` se removieron junto con la migración `a1b2c3d4e5f6`.
- **Service plan contracts** (`app/schemas/service_plan.py`) — `ServicePlanRead`, `ServicePlanCreate`, `ServicePlanUpdate`. `format_mix` se declara con cantidades **mensuales**. Validador interno `_validate_format_mix` exige outer keys ⊆ `Platform` literal y inner keys ⊆ `ContentFormat` literal con counts enteros > 0. Helpers `pieces_per_month_of(monthly_mix)` (display), `platforms_of(format_mix)`, `monthly_to_biweekly_format_mix(monthly_mix, cycle_start)` (reparte en 1ra/2da quincena con ceil/floor), `pieces_per_cycle_of(monthly_mix, cycle_start)` (total quincenal).
- **Content piece contracts** (`app/schemas/content_piece.py`) — `ContentPiece` with planning fields (`date`, `platform`, `pillar`, `format`, `theme`) and copy fields (`copy`, `cta`, `hashtags`, `design_notes`, `title`); `CycleOutput` aggregates a list of pieces plus `requires_manual_review` (pieces that failed validation after the retry budget).
- **Validator output** (`app/schemas/validation.py`) — `ValidationResult { is_valid, violations: list[str] }` returned by every Brand Compliance / Format check.

## Public API

- `app.schemas.client.{ClientRead, ClientCreate, ClientUpdate, OKRRead, OKRCreate, OKRProgress}`.
- `app.schemas.service_plan.{ServicePlanRead, ServicePlanCreate, ServicePlanUpdate, VALID_PLATFORMS, VALID_FORMATS, pieces_per_cycle_of, platforms_of}`.
- `app.schemas.content_piece.{ContentPiece, CycleOutput}`.
- `app.schemas.validation.ValidationResult`.

## Dependencies

- **Internal**: `app.core.types` (`ContentFormat`, `Pillar`, `Platform` `Literal` aliases used in `ContentPiece`).
- **External**: `pydantic` (v2).

## Quirks

_(none documented yet)_

Note: `ContentPiece.copy` shadows `pydantic.BaseModel.copy()`. The class file carries the inline `# type: ignore[assignment]  # Pydantic v2: shadows BaseModel.copy()` to acknowledge this (`app/schemas/content_piece.py:18`). If you need to clone a `ContentPiece`, use `model_copy(...)` instead of `.copy()` — los executors del workflow ya lo hacen. _(observed in code — likely a real Quirk; promote on next ingest)_

## Sources

- `app/schemas/client.py` — `ClientCreate`/`ClientUpdate` con `service_plan_id` requerido (sin validador Meta-only)
- `app/schemas/service_plan.py` — `ServicePlanCreate`/`Update`/`Read` + validador `_validate_format_mix` + helpers `pieces_per_cycle_of`/`platforms_of`
- `app/schemas/content_piece.py:12-29` — `ContentPiece` and `CycleOutput`
- `app/schemas/content_piece.py:18` — `# type: ignore[assignment]` for the `copy` shadow
- `app/schemas/validation.py:8-10` — `ValidationResult`
