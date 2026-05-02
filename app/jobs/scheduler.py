"""APScheduler bootstrap y registro de jobs."""

from __future__ import annotations

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.logging import get_logger

logger = get_logger(__name__)

_scheduler: AsyncIOScheduler | None = None


def get_scheduler() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = AsyncIOScheduler()
    return _scheduler


def setup_scheduler() -> AsyncIOScheduler:
    """Registra los jobs base. Se invoca al startup de FastAPI."""
    from app.jobs.cycle_generation_job import run_cycle_generation_job

    scheduler = get_scheduler()
    scheduler.add_job(
        run_cycle_generation_job,
        trigger=CronTrigger(day="1,16", hour=7, minute=0),
        id="biweekly_cycle_generation",
        replace_existing=True,
    )
    if not scheduler.running:
        scheduler.start()
    logger.info("scheduler_started", jobs=[j.id for j in scheduler.get_jobs()])
    return scheduler


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("scheduler_stopped")
        _scheduler = None
