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

- **Client / OKR contracts** (`app/schemas/client.py`) — `ClientRead`, `ClientCreate` (with `from_attributes` for ORM mapping in `Read`), `OKRRead`, `OKRCreate`, `OKRProgress`. Holds `ALLOWED_PLATFORMS = frozenset({"instagram", "facebook"})` and the `_only_meta_platforms` `field_validator` that gates client creation: anything outside `{instagram, facebook}` is rejected with HTTP 422 (`Value error, active_platforms solo acepta ['facebook', 'instagram']`).
- **Content piece contracts** (`app/schemas/content_piece.py`) — `ContentPiece` with planning fields (`date`, `platform`, `pillar`, `format`, `theme`) and copy fields (`copy`, `cta`, `hashtags`, `design_notes`, `title`); `CycleOutput` aggregates a list of pieces plus `requires_manual_review` (pieces that failed validation after the retry budget).
- **Validator output** (`app/schemas/validation.py`) — `ValidationResult { is_valid, violations: list[str] }` returned by every Brand Compliance / Format check.

## Public API

- `app.schemas.client.{ClientRead, ClientCreate, OKRRead, OKRCreate, OKRProgress, ALLOWED_PLATFORMS}`.
- `app.schemas.content_piece.{ContentPiece, CycleOutput}`.
- `app.schemas.validation.ValidationResult`.

## Dependencies

- **Internal**: `app.core.types` (`ContentFormat`, `Pillar`, `Platform` `Literal` aliases used in `ContentPiece`).
- **External**: `pydantic` (v2).

## Quirks

_(none documented yet)_

Note: `ContentPiece.copy` shadows `pydantic.BaseModel.copy()`. The class file carries the inline `# type: ignore[assignment]  # Pydantic v2: shadows BaseModel.copy()` to acknowledge this (`app/schemas/content_piece.py:18`). If you need to clone a `ContentPiece`, use `model_copy(...)` instead of `.copy()` — `strategy_coordinator` and `copy_generator` already do this. _(observed in code — likely a real Quirk; promote on next ingest)_

## Sources

- `app/schemas/client.py:9` — `ALLOWED_PLATFORMS = frozenset({"instagram", "facebook"})`
- `app/schemas/client.py:48-65` — `ClientCreate` + `_only_meta_platforms` validator
- `app/schemas/content_piece.py:12-29` — `ContentPiece` and `CycleOutput`
- `app/schemas/content_piece.py:18` — `# type: ignore[assignment]` for the `copy` shadow
- `app/schemas/validation.py:8-10` — `ValidationResult`
