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

The job catches per-client exceptions and logs them with `logger.error("cycle_generation_job_failed", ...)` so a single failed client doesn't abort the rest of the batch (`app/jobs/cycle_generation_job.py:17-22`).

A manual analogue exists in the API (`POST /api/triggers/generate-cycle/{slug}`) for ad-hoc runs.

## Public API

- `app.jobs.scheduler.get_scheduler() -> AsyncIOScheduler` — singleton accessor.
- `app.jobs.scheduler.setup_scheduler() -> AsyncIOScheduler` — registers `biweekly_cycle_generation` with `replace_existing=True` and starts the scheduler if not running.
- `app.jobs.scheduler.shutdown_scheduler() -> None` — graceful stop, logs `scheduler_stopped`.
- `app.jobs.cycle_generation_job.run_cycle_generation_job() -> None` — async entrypoint registered on the scheduler.

## Dependencies

- **Internal**: `app.agents.content.strategy_coordinator.run_strategy_coordinator`, `app.db.{session.SessionLocal, repositories.client_repo}`, `app.core.logging`.
- **External**: `apscheduler.schedulers.asyncio.AsyncIOScheduler`, `apscheduler.triggers.cron.CronTrigger`.

## Quirks

_(none documented yet)_

## Sources

- `app/jobs/scheduler.py:12-36` — singleton + `setup_scheduler` (cron `day="1,16", hour=7`)
- `app/jobs/scheduler.py:39-44` — `shutdown_scheduler` resets the global to `None` after stop
- `app/jobs/cycle_generation_job.py:13-24` — per-client try/except so one failure doesn't abort the batch
