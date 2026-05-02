---
type: component
name: db
path: app/db
confidence: inferred
last_verified: 2026-05-02
depends_on: [components/core, components/schemas]
depended_by: [components/agents-content, components/api, components/jobs, components/scripts, components/web]
owners: []
tags: [sqlalchemy, sqlite, persistence, audit, alembic]
---

## Purpose

SQLAlchemy 2.0 (`Mapped[T]` style) persistence layer. Sync sessions only — async is reserved for HTTP services. **Six tables** across two Alembic migrations (baseline `f2881dbef2fb` + `724f6c025ce0_add_content_pieces_and_agent_messages`):

- `clients` — slug-keyed; stores `active_platforms` and `pillars` distribution as JSON.
- `okrs` — child of client; per-quarter active flag.
- `content_cycles` — generated grid metadata: window, status (`draft` by default), Notion page id, approved-at/by. Has `pieces` relationship.
- `content_pieces` — each piece in a cycle. Structural fields (`date`, `platform`, `pillar`, `format`, `theme`, `title`) and LLM-editable fields (`copy`, `cta`, `hashtags`, `design_notes`). Status + violations + HITL fields (`manual_override_reason`, `overridden_violations`, `validators_rules_hash` reserved/unpopulated). Indexed on `cycle_id`.
- `agent_runs` — auditing of every agent execution: `agent_name`, `client_id`, `status` (`running|success|failed`), `started_at`, `finished_at`, `input_hash`, `output_hash`, `tokens_used`, `cost_usd`, `metadata_json`. Now actually populated for tokens/cost via the aggregate of related `agent_messages`.
- `agent_messages` — per-step trace for each `Agent.arun()`. Keyed by `agent_run_id` with monotonic `sequence_number`. JSON `content` shape: `{"system", "user", "response", "model", "finish_reason"?, "extra"?}`. Plus `tokens_in`, `tokens_out`, `cost_usd` (all nullable — Agno omits metrics on streaming/partial errors).

Repositories under `app/db/repositories/` are pure DB layer — they **never** call external APIs (per CLAUDE.md layer rules).

## Public API

- `app.db.base.Base` — declarative base.
- `app.db.session.{engine, SessionLocal, get_db}` — sync engine + `sessionmaker`. SQLite-specific `connect_args={"check_same_thread": False}` when `DATABASE_URL` starts with `sqlite`.
- `app.db.models.{Client, OKR, ContentCycle, ContentPiece, AgentRun, AgentMessage}` — all loaded via `app/db/models/__init__.py` (load-bearing — see Quirks).
- `app.db.repositories.client_repo`: `get_by_slug(db, slug)`, `get_by_id(db, client_id)`, `list_active(db)`, `create(db, ClientCreate)`.
- `app.db.repositories.agent_run_repo`: `create(db, agent_name, input_hash, client_id=None, metadata=None)`, `mark_finished(db, run_id, output_hash=None, tokens_used=None, cost_usd=None)`, `mark_failed(db, run_id, error_message)`.
- `app.db.repositories.content_piece_repo`: `create(db, *, cycle_id, ..., status, violations) -> ContentPiece`, `get_by_id(db, piece_id)`, `get_by_cycle(db, cycle_id)`, `approve_with_override(db, piece_id, *, reason, current_violations)`, `update_fields_and_revalidate(db, piece_id, *, copy, cta, hashtags, design_notes, new_violations, new_status)`.
- `app.db.repositories.agent_message_repo`: `append(db, *, agent_run_id, agent_name, role, content, tokens_in=None, tokens_out=None, cost_usd=None) -> AgentMessage` (auto-increments `sequence_number`), `list_by_run_id(db, agent_run_id)`, `aggregate_metrics_by_run(db, agent_run_id) -> {"tokens_used": int, "cost_usd": float}`.

## Dependencies

- **Internal**: `app.config.settings.DATABASE_URL`, `app.schemas.client.ClientCreate` (used by `client_repo.create`).
- **External**: `sqlalchemy` (Core + ORM), `alembic`.

## Quirks

### models-init-load-bearing-for-autogenerate

**Symptom:** A new model exists in `app/db/models/<name>.py` and inherits `Base`, but `uv run alembic revision --autogenerate -m "..."` produces an empty migration (no `op.create_table` for the new model).
**Root cause:** `migrations/env.py` does `from app.db import models  # noqa: F401` to populate `Base.metadata`. If the new model isn't re-exported in `app/db/models/__init__.py`, it's never imported during the autogenerate sweep and Alembic doesn't see it.
**Workaround:** Add the new class to the imports AND the `__all__` list in `app/db/models/__init__.py`. Re-run autogenerate.
**Prevention:** Treat `app/db/models/__init__.py` as load-bearing infrastructure. The file has a comment block explaining this. After autogenerate, eyeball the produced migration to confirm the expected tables/columns appear before running `upgrade head`.
**Source:** `app/db/models/__init__.py`, `migrations/env.py:12`, commit `4e35d16`.

### metadata-json-column-name

**Symptom:** `AgentRun` exposes its JSON column as `metadata_json`, not `metadata`.
**Root cause:** `metadata` is a reserved attribute on SQLAlchemy's declarative `Base` (it's the `MetaData` registry). Using `metadata` on a model would shadow it.
**Workaround:** Use `metadata_json` when reading/writing audit metadata. Same pattern applies to any future model that wants a dict column.
**Prevention:** Don't rename it back. The collision is silent at import time and only blows up at table-mapping time.
**Source:** `app/db/models/agent_run.py`.

### naive-utcnow-deprecated

**Symptom:** `agent_run_repo.mark_finished` / `mark_failed` use `datetime.utcnow()`, which is deprecated in Python ≥ 3.12.
**Root cause:** Pre-existing code; not yet migrated to `datetime.now(timezone.utc)`.
**Workaround:** Aware-vs-naive doesn't matter today because the column is stored without timezone. Comparisons in the same codebase work.
**Prevention:** When migrating to Python 3.12+, change to `datetime.now(timezone.utc)` and verify alembic-generated columns use `DateTime(timezone=True)` if you want true tz-awareness. _(observation — needs verification when 3.12 lands)_
**Source:** `app/db/repositories/agent_run_repo.py`.

## Sources

- `app/db/session.py` — engine + `sessionmaker` config
- `app/db/models/__init__.py` — load-bearing imports + `__all__`
- `app/db/models/client.py` — `Client` table + relationships (`okrs`, `cycles`, `runs`)
- `app/db/models/okr.py` — `OKR` schema
- `app/db/models/content_cycle.py` — `ContentCycle` schema, default `status="draft"`, has `pieces` relationship
- `app/db/models/content_piece.py` — `ContentPiece` schema (Unit 2 of Fase 1)
- `app/db/models/agent_run.py` — `AgentRun` schema with `input_hash`/`output_hash`/`status`/`tokens_used`/`cost_usd` + `messages` relationship
- `app/db/models/agent_message.py` — `AgentMessage` schema (Unit 2 of Fase 1)
- `app/db/repositories/client_repo.py` — client CRUD
- `app/db/repositories/agent_run_repo.py` — run lifecycle helpers
- `app/db/repositories/content_piece_repo.py` — piece CRUD + HITL helpers
- `app/db/repositories/agent_message_repo.py` — message append + run-level aggregate
- `migrations/versions/f2881dbef2fb_initial_schema.py` — baseline migration
- `migrations/versions/724f6c025ce0_add_content_pieces_and_agent_messages.py` — Unit 2 migration
