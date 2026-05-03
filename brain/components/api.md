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

UI surface (HTML + HTMX, Fase 1 + Fase 2) — fully described in [[components/web]]:

- Read-only: `GET /`, `/clients`, `/clients/{slug}`, `/clients/{slug}/cycles/{id}`, `/clients/{slug}/runs`, `/pieces/{id}`, `/runs/{run_id}/timeline`, `/prompts`.
- HITL piece: `POST /pieces/{id}/approve-override`, `POST /pieces/{id}/edit`.
- Trigger: `POST /clients/{slug}/generate` (BackgroundTask + HTMX polling), `GET /api/runs/{run_id}/status?slug=...` (polling partial; `?slug=` es IDOR guard).
- CRUD clientes (Fase 2): `GET /clients/new`, `POST /clients`, `GET /clients/{slug}/edit`, `POST /clients/{slug}/edit`, `POST /clients/{slug}/toggle-active`.
- Brand Vault editor (Fase 2): `GET/POST /clients/{slug}/brand-vault`.
- Prompts editor (Fase 2): `GET /prompts/{name:path}/edit`, `POST /prompts/{name:path}/edit`.
- Sync manual a Notion (Fase 2): `POST /pieces/{id}/sync-notion`, `POST /clients/{slug}/cycles/{id}/sync-notion`.
- Settings page (Fase 2): `GET /settings`, `POST /settings` (handlers async — usan `AsyncAnthropic.models.list()` con timeout para validar la key contra Anthropic en save).

## Public API

- `app/main.py` — `app: FastAPI` with `lifespan` that runs `seed_prompts_if_empty()` (envuelto en `try/except OperationalError` para tolerar tabla `prompts` ausente — ver Quirk) y `setup_scheduler()` / `shutdown_scheduler()`. Mounts `/static` (StaticFiles) y 12 routers (3 JSON + 10 UI: dashboard, clients, cycles, pieces, runs, triggers, brand_vault, prompts, notion_sync, settings). The `__main__` block hardcodes `host=127.0.0.1`; `ALLOW_NON_LOOPBACK=1` is the documented escape hatch (auth-less era only).
- `app/api/deps.py` — `get_db()` FastAPI dependency yielding a `Session`. Also exports a `templates: Jinja2Templates` singleton built from `Environment(loader=FileSystemLoader("app/templates"), autoescape=True)`.
- `app/api/services/strategy_runner.py` — `create_agent_run_for_strategy(db, *, client_id, client_slug, weekly_trends=None) -> AgentRun`. Shared helper used by the cron (`app/jobs/cycle_generation_job.py`), the JSON trigger (`app/api/routes/triggers.py`) and the UI trigger (`app/api/routes/ui/triggers.py`) so all three create the audit row before the coordinator runs.
- `app/api/routes/health.py` — `router` (no prefix; `/health`, `/health/detailed`).
- `app/api/routes/clients.py` — `router` (mounted at `/api/clients`, tag `clients`).
- `app/api/routes/triggers.py` — `router` (mounted at `/api/triggers`, tag `triggers`).
- `app/api/routes/ui/{dashboard,clients,cycles,pieces,runs,triggers,brand_vault,prompts,notion_sync,settings}.py` — UI HTMX routers; see [[components/web]] for endpoint details and security model.

## Dependencies

- **Internal**: `app.config.settings`, `app.core.{logging, exceptions}`, `app.db.{session.SessionLocal, repositories.{client_repo, agent_run_repo, content_piece_repo, service_plan_repo}}`, `app.schemas.{client, piece_actions, weekly_trend, service_plan}`, `app.services.notion.client.NotionClient`, `app.api.services.strategy_runner.{create_agent_run_for_strategy, run_workflow_for_run}`, `app.workflows.content_workflow.build_content_workflow`, `app.validators.{brand_compliance, format_validator}` (used inside `app/api/routes/ui/pieces.py` for HITL re-validation), `app.jobs.scheduler.{setup_scheduler, shutdown_scheduler}`.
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
**Workaround:** None today; consumers can't read inactive clients via this endpoint. La UI (Fase 2) usa `client_repo.list_all` directamente desde `/clients`.
**Prevention:** When the inactive-listing requirement materializes, add a switch en el JSON endpoint hacia `client_repo.list_all(db)` para el branch `active_only=false`.
**Source:** `app/api/routes/clients.py`.

### lifespan-hooks-tolerate-missing-tables

**Symptom:** Después de pull con migraciones nuevas, levantar el server con `uvicorn app.main:app --reload` sin haber corrido `alembic upgrade head` rompe el arranque con `OperationalError: no such table: prompts`. La app no llega a servir requests.
**Root cause:** El lifespan llama `seed_prompts_if_empty()` que ejecuta `SELECT count(name) FROM prompts`. Si la tabla todavía no existe, el lifespan crashea y FastAPI aborta el bootstrap. Friction grande para el dev workflow: el orden "pull → uvicorn → ver UI → recordar correr alembic" se rompe.
**Workaround:** Correr `uv run alembic upgrade head` antes de levantar el server. Si el lifespan ya crashó, no hay daño persistente; arrancar de nuevo después del upgrade.
**Prevention:** El lifespan envuelve `seed_prompts_if_empty()` en `try/except OperationalError` y loggea `prompts_seed_skipped` con el mensaje. El server arranca; el primer hit a un endpoint que use `load_prompt` cae al fallback de disk hasta que se corra el upgrade y se reinicie. Aplicar el mismo patrón a cualquier hook de lifespan futuro que toque tablas.
**Source:** `app/main.py:lifespan`, `app/core/prompts.py:seed_prompts_if_empty`, working-tree fix de Fase 2 (sin commit).

## Sources

- `app/main.py` — FastAPI app + lifespan + router mounting + `/static` mount + `__main__` loopback bind
- `app/api/deps.py` — `get_db` session generator + `templates` Jinja2 singleton with explicit autoescape
- `app/api/services/strategy_runner.py` — shared `create_agent_run_for_strategy` helper
- `app/api/routes/health.py` — `/health/detailed` aggregates per-service check dicts
- `app/api/routes/clients.py` — list / get / create
- `app/api/routes/triggers.py` — `POST /generate-cycle/{slug}` creates the `agent_run` via the helper before invoking the coordinator
- `app/api/routes/ui/` — see [[components/web]]
- `app/api/services/brand_vault_editor.py` — Brand Vault save + reindex en BackgroundTask (Fase 2)
- `app/api/services/notion_sync.py` — sync MANUAL piece-by-piece o cycle-completo a Notion DB Grilla (Fase 2)
