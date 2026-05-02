---
type: component
name: api
path: app/api
confidence: inferred
last_verified: 2026-05-02
depends_on: [components/agents-content, components/db, components/schemas, components/services-notion, components/core]
depended_by: []
owners: []
tags: [fastapi, http, routes]
---

## Purpose

FastAPI HTTP surface. Holds **no business logic** — every route either calls an agent (`/api/triggers/...`), a repository (`/api/clients/...`) or a Notion service (`/health/detailed`). Mounted in `app/main.py` together with the APScheduler lifespan that runs the biweekly cron.

Routes today (full set):

- `GET /health` — liveness, returns `{"status": "ok"}`.
- `GET /health/detailed` — Notion + DB integration status. Never fails the HTTP request: integration errors land as `{"ok": false, "service": ..., "error": ...}` items inside `checks`.
- `GET /api/clients/?active_only=true` — list active clients (`active_only=false` currently still calls `list_active`, see Quirks).
- `GET /api/clients/{client_slug}` — fetch one client; 404 if missing.
- `POST /api/clients/` — create client (Pydantic-validated; Meta-only platforms enforced at schema layer); 409 on slug conflict.
- `POST /api/triggers/generate-cycle/{client_slug}` — manually run the Strategy Coordinator for that client and return the `CycleOutput` JSON.

## Public API

- `app/main.py:35-44` — `app: FastAPI` with `lifespan` that calls `setup_scheduler()` / `shutdown_scheduler()`.
- `app/api/deps.py:13` — `get_db()` FastAPI dependency yielding a `Session`.
- `app/api/routes/health.py` — `router` (no prefix; `/health`, `/health/detailed`).
- `app/api/routes/clients.py` — `router` (mounted at `/api/clients`, tag `clients`).
- `app/api/routes/triggers.py` — `router` (mounted at `/api/triggers`, tag `triggers`).

## Dependencies

- **Internal**: `app.config.settings`, `app.core.{logging, exceptions}`, `app.db.{session.SessionLocal, repositories.client_repo}`, `app.schemas.client`, `app.services.notion.client.NotionClient`, `app.agents.content.strategy_coordinator.run_strategy_coordinator`, `app.jobs.scheduler.{setup_scheduler, shutdown_scheduler}`.
- **External**: `fastapi`, `sqlalchemy.orm.Session`.

## Quirks

_(none documented yet)_

Note: `app/api/routes/clients.py:18` — both branches of `if active_only` call `client_repo.list_active(db)`, so `active_only=false` returns the same result as `active_only=true`. _(unclear — possibly intentional placeholder; needs verification)_

## Sources

- `app/main.py:26-44` — FastAPI app + lifespan + router mounting
- `app/api/deps.py:13-18` — `get_db` session generator
- `app/api/routes/health.py:24-52` — `/health/detailed` aggregates per-service check dicts
- `app/api/routes/clients.py:16-34` — list / get / create
- `app/api/routes/triggers.py:16-24` — `POST /generate-cycle/{slug}` calls `run_strategy_coordinator` directly
