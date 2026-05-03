---
type: component
name: jobs
path: app/jobs
confidence: inferred
last_verified: 2026-05-02
depends_on: [components/agents-content, components/db, components/core]
depended_by: [components/api]
owners: []
tags: [scheduler, apscheduler, cron]
---

## Purpose

APScheduler bootstrap. Started/stopped from FastAPI's `lifespan` context (`app/main.py:27-32`). Holds exactly one job today:

| Job id | Trigger | Function |
|---|---|---|
| `biweekly_cycle_generation` | `CronTrigger(day="1,16", hour=7, minute=0)` | iterates active clients and runs `run_strategy_coordinator` per client |

The job creates an `agent_run` row per client via `create_agent_run_for_strategy` (`app/api/services/strategy_runner.py`) **before** invoking the coordinator, then passes `agent_run_id=run.id` into `run_strategy_coordinator`. Per-client exceptions are caught, logged with `logger.error("cycle_generation_job_failed", ...)` and reflected in `agent_run_repo.mark_failed` as defense-in-depth so the run row never stays `running` forever after a silent crash.

Two manual analogues exist:
- `POST /api/triggers/generate-cycle/{slug}` — JSON, sync (waits for the coordinator to finish), used by curl/scripts.
- `POST /clients/{slug}/generate` — UI, dispatches the coordinator in a `BackgroundTask` and returns `run_id` for HTMX polling. See [[components/web]] and [[components/api]].

## Public API

- `app.jobs.scheduler.get_scheduler() -> AsyncIOScheduler` — singleton accessor; **lazy** (crea uno nuevo si no existe). Usar solo desde el lifespan.
- `app.jobs.scheduler.peek_scheduler() -> AsyncIOScheduler | None` — devuelve el global solo si ya fue inicializado, sin crear. Usar desde la UI / endpoints para inspección sin generar instancias huérfanas.
- `app.jobs.scheduler.inspect_biweekly_health() -> dict[str, object]` — devuelve `{status, detail, next_run_time}` para el panel del dashboard. `status ∈ {"ok", "warning", "unknown"}`. Cubre falso-positivo del thread crasheado: `running=True` + `next_run_time=None` → `warning`.
- `app.jobs.scheduler.BIWEEKLY_JOB_ID = "biweekly_cycle_generation"` — constante del job id; usar en lugar del literal.
- `app.jobs.scheduler.setup_scheduler() -> AsyncIOScheduler` — registers `biweekly_cycle_generation` with `replace_existing=True` and starts the scheduler if not running.
- `app.jobs.scheduler.shutdown_scheduler() -> None` — graceful stop, logs `scheduler_stopped`.
- `app.jobs.cycle_generation_job.run_cycle_generation_job() -> None` — async entrypoint registered on the scheduler.

## Dependencies

- **Internal**: `app.agents.content.strategy_coordinator.run_strategy_coordinator`, `app.api.services.strategy_runner.create_agent_run_for_strategy`, `app.db.{session.SessionLocal, repositories.{client_repo, agent_run_repo}}`, `app.core.logging`.
- **External**: `apscheduler.schedulers.asyncio.AsyncIOScheduler`, `apscheduler.triggers.cron.CronTrigger`.

## Quirks

### peek-scheduler-not-get-scheduler-for-inspection

**Symptom:** El dashboard hitea muy temprano (antes de que `lifespan` corra `setup_scheduler`), llama a `get_scheduler()` para inspeccionar el estado, y se crea silenciosamente un `AsyncIOScheduler` huérfano (sin jobs, no started). El indicador del panel reporta "scheduler corriendo" como `False` (técnicamente correcto pero inútil) y queda una instancia que el `shutdown_scheduler` ya no encuentra. Además, si después corre `setup_scheduler`, hace un segundo scheduler en otro var y el global apunta al huérfano.
**Root cause:** `get_scheduler()` es lazy: si `_scheduler is None`, crea uno. Útil dentro de `setup_scheduler()` que sí quiere asegurar que exista. Roto para inspección desde la UI.
**Workaround:** `peek_scheduler() -> AsyncIOScheduler | None` devuelve `_scheduler` directo sin crear. `inspect_biweekly_health()` lo usa y traduce a `{status, detail, next_run_time}` para el panel. Para "scheduler healthy" hay que chequear `scheduler.running` AND `scheduler.get_job(BIWEEKLY_JOB_ID).next_run_time is not None` — `running=True` solo no alcanza porque cubre el caso "thread crasheó pero el flag quedó".
**Prevention:** Cualquier endpoint UI que inspeccione el scheduler debe usar `peek_scheduler()` + `inspect_biweekly_health()`, nunca `get_scheduler()`. Si hace falta inspeccionar otro job, agregar otra constante `*_JOB_ID` y otra `inspect_*_health` (no parametrizar — el shape del status es per-job semántico).
**Source:** `app/jobs/scheduler.py:{peek_scheduler,inspect_biweekly_health,BIWEEKLY_JOB_ID}`, consumido por `app/api/routes/ui/dashboard.py:_build_system_status`.

## Sources

- `app/jobs/scheduler.py` — singleton + `setup_scheduler` (cron `day="1,16", hour=7`) + `shutdown_scheduler` resets the global to `None` after stop; `peek_scheduler` + `inspect_biweekly_health` para inspección no-destructiva (Fase 2)
- `app/jobs/cycle_generation_job.py` — per-client run-creation + try/except so one failure doesn't abort the batch + defense-in-depth `mark_failed`
