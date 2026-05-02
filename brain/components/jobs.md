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

- `app.jobs.scheduler.get_scheduler() -> AsyncIOScheduler` — singleton accessor.
- `app.jobs.scheduler.setup_scheduler() -> AsyncIOScheduler` — registers `biweekly_cycle_generation` with `replace_existing=True` and starts the scheduler if not running.
- `app.jobs.scheduler.shutdown_scheduler() -> None` — graceful stop, logs `scheduler_stopped`.
- `app.jobs.cycle_generation_job.run_cycle_generation_job() -> None` — async entrypoint registered on the scheduler.

## Dependencies

- **Internal**: `app.agents.content.strategy_coordinator.run_strategy_coordinator`, `app.api.services.strategy_runner.create_agent_run_for_strategy`, `app.db.{session.SessionLocal, repositories.{client_repo, agent_run_repo}}`, `app.core.logging`.
- **External**: `apscheduler.schedulers.asyncio.AsyncIOScheduler`, `apscheduler.triggers.cron.CronTrigger`.

## Quirks

_(none documented yet)_

## Sources

- `app/jobs/scheduler.py` — singleton + `setup_scheduler` (cron `day="1,16", hour=7`) + `shutdown_scheduler` resets the global to `None` after stop
- `app/jobs/cycle_generation_job.py` — per-client run-creation + try/except so one failure doesn't abort the batch + defense-in-depth `mark_failed`
