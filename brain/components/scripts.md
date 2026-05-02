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

- **`seed_dev_data`** — inserts the synthetic `nike` client (`is_active=True`, `active_platforms=["instagram","facebook"]`, four pillars summing to 1.0) plus three OKRs for `2026-Q2`. Idempotent: skips if `nike` already exists. Used right after `alembic upgrade head` to get a working database for local development.
- **`index_brand_vault`** — argparse CLI that calls `app.knowledge.vault_indexer.index_brand_vault` for a given client slug. Source defaults to `brand_vaults/{slug}.md`; `--source` overrides. Exits 1 if the source file is missing.

These are dev/operational tools — not part of the runtime path.

## Public API

- Invocations:
  - `uv run python -m scripts.seed_dev_data`
  - `uv run python -m scripts.index_brand_vault --client <slug> [--source <path>]`
- Functions: `scripts.seed_dev_data.seed()`, `scripts.index_brand_vault.main()`.

## Dependencies

- **Internal**: `app.db.{models.OKR, repositories.client_repo, session.SessionLocal}`, `app.schemas.client.ClientCreate`, `app.knowledge.vault_indexer.index_brand_vault`.
- **External**: stdlib `argparse`, `sys`, `pathlib`.

## Quirks

_(none documented yet)_

## Sources

- `scripts/seed_dev_data.py:13-64` — Nike seed (idempotent on slug existence; client + 3 OKRs)
- `scripts/seed_dev_data.py:10` — `PLATFORMS = ["instagram", "facebook"]` (matches `ALLOWED_PLATFORMS`)
- `scripts/index_brand_vault.py:17-34` — argparse CLI; `--source` defaults to `brand_vaults/{client}.md`
