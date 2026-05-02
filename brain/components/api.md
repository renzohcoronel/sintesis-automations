---
type: component
name: api
path: app/api
confidence: inferred
last_verified: 2026-05-02
depends_on: [components/agents-content, components/db, components/schemas, components/services-notion, components/core, components/validators]
depended_by: [components/web]
owners: []
tags: [fastapi, http, routes, background-tasks]
---

## Purpose

FastAPI HTTP surface. Holds **no business logic** — every route either calls an agent, a repository or a Notion service. Mounted in `app/main.py` together with the APScheduler lifespan that runs the biweekly cron, the `/static` mount for vendored UI assets, and the UI routers under `app/api/routes/ui/` (see [[components/web]]).

JSON API:

- `GET /health` — liveness, returns `{"status": "ok"}`.
- `GET /health/detailed` — Notion + DB integration status. Never fails the HTTP request: integration errors land as `{"ok": false, "service": ..., "error": ...}` items inside `checks`.
- `GET /api/clients/?active_only=true` — list active clients (`active_only=false` currently still calls `list_active`, see Quirks).
- `GET /api/clients/{client_slug}` — fetch one client; 404 if missing.
- `POST /api/clients/` — create client (Pydantic-validated; Meta-only platforms enforced at schema layer); 409 on slug conflict.
- `POST /api/triggers/generate-cycle/{client_slug}` — manually run the Strategy Coordinator for that client and return the `CycleOutput` JSON. Internally creates the `agent_run` row via `create_agent_run_for_strategy` (`app/api/services/strategy_runner.py`) before dispatching the coordinator.

UI surface (HTML + HTMX, Fase 1) — fully described in [[components/web]]:

- `GET /`, `/clients/{slug}`, `/clients/{slug}/cycles/{id}`, `/pieces/{id}`, `/runs/{run_id}/timeline`.
- `POST /pieces/{id}/approve-override`, `POST /pieces/{id}/edit`.
- `POST /clients/{slug}/generate` (BackgroundTask + HTMX polling).
- `GET /api/runs/{run_id}/status?slug=...` (polling partial; `?slug=` is the IDOR guard).

## Public API

- `app/main.py` — `app: FastAPI` with `lifespan` that calls `setup_scheduler()` / `shutdown_scheduler()`. Mounts `/static` (StaticFiles) and 8 routers (3 JSON + 6 UI). The `__main__` block hardcodes `host=127.0.0.1`; `ALLOW_NON_LOOPBACK=1` is the documented escape hatch (auth-less era only).
- `app/api/deps.py` — `get_db()` FastAPI dependency yielding a `Session`. Also exports a `templates: Jinja2Templates` singleton built from `Environment(loader=FileSystemLoader("app/templates"), autoescape=True)`.
- `app/api/services/strategy_runner.py` — `create_agent_run_for_strategy(db, *, client_id, client_slug, weekly_trends=None) -> AgentRun`. Shared helper used by the cron (`app/jobs/cycle_generation_job.py`), the JSON trigger (`app/api/routes/triggers.py`) and the UI trigger (`app/api/routes/ui/triggers.py`) so all three create the audit row before the coordinator runs.
- `app/api/routes/health.py` — `router` (no prefix; `/health`, `/health/detailed`).
- `app/api/routes/clients.py` — `router` (mounted at `/api/clients`, tag `clients`).
- `app/api/routes/triggers.py` — `router` (mounted at `/api/triggers`, tag `triggers`).
- `app/api/routes/ui/{dashboard,clients,cycles,pieces,runs,triggers}.py` — UI HTMX routers; see [[components/web]] for endpoint details and security model.

## Dependencies

- **Internal**: `app.config.settings`, `app.core.{logging, exceptions}`, `app.db.{session.SessionLocal, repositories.{client_repo, agent_run_repo, content_piece_repo, agent_message_repo}}`, `app.schemas.{client, piece_actions, weekly_trend}`, `app.services.notion.client.NotionClient`, `app.agents.content.strategy_coordinator.run_strategy_coordinator`, `app.validators.{brand_compliance, format_validator}` (used inside `app/api/routes/ui/pieces.py` for HITL re-validation), `app.jobs.scheduler.{setup_scheduler, shutdown_scheduler}`.
- **External**: `fastapi`, `sqlalchemy.orm.Session`, `jinja2`, `python-multipart`.

## Quirks

### background-tasks-need-own-session

**Symptom:** Background work spawned via `BackgroundTasks.add_task(...)` raises `DetachedInstanceError` or silently writes to a closed connection; first poll on a freshly-dispatched run can 404 because the `agent_run` row hasn't landed yet.
**Root cause:** `Depends(get_db)` closes the session as soon as the handler returns. `BackgroundTasks` run **after** that, on the same event loop. The captured session is dead. Additionally, deferring the row creation into the task means the response advertises a `run_id` that doesn't exist yet, and a 2-second poll loses the race.
**Workaround:** The background callable opens its own `SessionLocal()` and closes it in `finally`. Pass primitive IDs (not ORM objects) into `add_task`. Insert any row the client will immediately poll for **synchronously in the handler**, before `add_task`. Working shape lives in `app/api/routes/ui/triggers.py:_run_strategy_in_background` — it owns the session end-to-end and has a `try/except` that calls `agent_run_repo.mark_failed` so the polling client never sees `running` forever after a silent crash.
**Prevention:** When adding a new `BackgroundTasks` endpoint, follow the same shape. The pattern is documented end-to-end in `docs/solutions/best-practices/fastapi-background-tasks-own-db-session-2026-05-02.md`.
**Source:** `app/api/routes/ui/triggers.py`, commit `8ed83ae`, learning doc above.

### active-only-flag-noop

**Symptom:** `GET /api/clients/?active_only=false` returns the same list as `active_only=true`.
**Root cause:** Both branches of the ternary in `app/api/routes/clients.py` call `client_repo.list_active(db)`. _(unclear — possibly an intentional placeholder; needs verification)_
**Workaround:** None today; consumers can't read inactive clients via this endpoint.
**Prevention:** When the inactive-listing requirement materializes, add `client_repo.list_all(db)` and route the false branch there.
**Source:** `app/api/routes/clients.py`.

## Sources

- `app/main.py` — FastAPI app + lifespan + router mounting + `/static` mount + `__main__` loopback bind
- `app/api/deps.py` — `get_db` session generator + `templates` Jinja2 singleton with explicit autoescape
- `app/api/services/strategy_runner.py` — shared `create_agent_run_for_strategy` helper
- `app/api/routes/health.py` — `/health/detailed` aggregates per-service check dicts
- `app/api/routes/clients.py` — list / get / create
- `app/api/routes/triggers.py` — `POST /generate-cycle/{slug}` creates the `agent_run` via the helper before invoking the coordinator
- `app/api/routes/ui/` — see [[components/web]]
