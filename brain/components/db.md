---
type: component
name: db
path: app/db
confidence: inferred
last_verified: 2026-05-02
depends_on: [components/core, components/schemas]
depended_by: [components/agents-content, components/api, components/jobs, components/scripts]
owners: []
tags: [sqlalchemy, sqlite, persistence, audit]
---

## Purpose

SQLAlchemy 2.0 (`Mapped[T]` style) persistence layer. Sync sessions only — async is reserved for HTTP services. Four tables, single Alembic baseline:

- `clients` — slug-keyed; stores `active_platforms` and `pillars` distribution as JSON.
- `okrs` — child of client; per-quarter active flag.
- `content_cycles` — generated grid metadata: window, status (`draft` by default), Notion page id, approved-at/by.
- `agent_runs` — auditing of every agent execution: `agent_name`, `client_id`, `status` (`running|success|failed`), `started_at`, `finished_at`, `input_hash`, `output_hash`, `tokens_used`, `cost_usd`, `metadata_json`.

Repositories under `app/db/repositories/` are pure DB layer — they **never** call external APIs (per CLAUDE.md layer rules).

## Public API

- `app.db.base.Base` — declarative base.
- `app.db.session.{engine, SessionLocal, get_db}` — sync engine + `sessionmaker`. SQLite-specific `connect_args={"check_same_thread": False}` is added when `DATABASE_URL` starts with `sqlite` (`app/db/session.py:17`).
- `app.db.models.{Client, OKR, ContentCycle, AgentRun}` — all loaded via `app/db/models/__init__.py`.
- `app.db.repositories.client_repo`: `get_by_slug(db, slug)`, `get_by_id(db, client_id)`, `list_active(db)`, `create(db, ClientCreate)`.
- `app.db.repositories.agent_run_repo`: `create(db, agent_name, input_hash, client_id=None, metadata=None)`, `mark_finished(db, run_id, output_hash=None, tokens_used=None, cost_usd=None)`, `mark_failed(db, run_id, error_message)`.

## Dependencies

- **Internal**: `app.config.settings.DATABASE_URL`, `app.schemas.client.ClientCreate` (used by `client_repo.create`).
- **External**: `sqlalchemy` (Core + ORM).

## Quirks

_(none documented yet)_

Notes (each unverified, kept as observations):
- The `AgentRun` JSON column is named `metadata_json` (not `metadata`) because `metadata` collides with `Base.metadata` (`app/db/models/agent_run.py:33`). _(inferred from naming pattern — needs verification)_
- `agent_run_repo.mark_finished` / `mark_failed` use `datetime.utcnow()` (`app/db/repositories/agent_run_repo.py:44, 60`) — naive UTC datetimes, deprecated in Python ≥ 3.12. _(inferred — needs verification)_

## Sources

- `app/db/session.py:13-20` — engine + `sessionmaker` config
- `app/db/models/client.py:19-35` — `Client` table + relationships (`okrs`, `cycles`, `runs`)
- `app/db/models/okr.py:16-29` — `OKR` schema
- `app/db/models/content_cycle.py:18-31` — `ContentCycle` schema, default `status="draft"`
- `app/db/models/agent_run.py:17-35` — `AgentRun` schema with `input_hash`/`output_hash`/`status`/`tokens_used`/`cost_usd`
- `app/db/repositories/client_repo.py:12-37` — client CRUD
- `app/db/repositories/agent_run_repo.py:13-62` — run lifecycle helpers
