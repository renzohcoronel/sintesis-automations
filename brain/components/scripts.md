---
type: component
name: scripts
path: scripts
confidence: inferred
last_verified: 2026-05-02
depends_on: [components/db, components/knowledge, components/schemas]
depended_by: []
owners: []
tags: [cli, dev-tools, seed, lancedb]
---

## Purpose

CLI utilities run from `uv run python -m scripts.<name>`. Two scripts today:

- **`seed_dev_data`** — inserts the `standard-meta` `ServicePlan` (Instagram + Facebook con un mix de reels/carruseles/stories/posts) y luego el cliente sintético `nike` asignado a ese plan, con tres OKRs para `2026-Q2`. Idempotente tanto en el plan como en el cliente: ambos se skipean si ya existen. La migración `a1b2c3d4e5f6` además crea un plan `legacy-default` antes de borrar `clients.active_platforms` y `clients.pillars`.
- **`index_brand_vault`** — argparse CLI that calls `app.knowledge.vault_indexer.index_brand_vault` for a given client slug. Source defaults to `brand_vaults/{slug}.md`; `--source` overrides. Exits 1 if the source file is missing.

These are dev/operational tools — not part of the runtime path.

## Public API

- Invocations:
  - `uv run python -m scripts.seed_dev_data`
  - `uv run python -m scripts.index_brand_vault --client <slug> [--source <path>]`
- Functions: `scripts.seed_dev_data.seed()`, `scripts.index_brand_vault.main()`.

## Dependencies

- **Internal**: `app.db.{models.OKR, repositories.{client_repo, service_plan_repo}, session.SessionLocal}`, `app.schemas.{client.ClientCreate, service_plan.ServicePlanCreate}`, `app.knowledge.vault_indexer.index_brand_vault`.
- **External**: stdlib `argparse`, `sys`, `pathlib`.

## Quirks

_(none documented yet)_

## Sources

- `scripts/seed_dev_data.py` — `standard-meta` `ServicePlan` + Nike client + 3 OKRs (idempotente por slug)
- `scripts/index_brand_vault.py:17-34` — argparse CLI; `--source` defaults to `brand_vaults/{client}.md`
