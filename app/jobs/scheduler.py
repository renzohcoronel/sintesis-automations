"""APScheduler bootstrap y registro de jobs."""

from __future__ import annotations

from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.logging import get_logger

logger = get_logger(__name__)

BIWEEKLY_JOB_ID = "biweekly_cycle_generation"

_scheduler: AsyncIOScheduler | None = None


def get_scheduler() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = AsyncIOScheduler()
    return _scheduler


def peek_scheduler() -> AsyncIOScheduler | None:
    """Devuelve el scheduler global solo si ya fue inicializado.

    A diferencia de `get_scheduler()`, no lo crea lazy — útil para inspección
    desde la UI sin generar un scheduler huérfano si setup_scheduler() todavía
    no corrió (p.ej. dashboard hit muy temprano en el startup).
    """
    return _scheduler


def inspect_biweekly_health() -> dict[str, object]:
    """Estado del scheduler + job biweekly para el panel del dashboard.

    Retorna `{status, detail, next_run_time}`:
    - `ok`      : scheduler corriendo Y job tiene next_run_time
    - `warning` : scheduler corriendo pero job no programado, o scheduler no iniciado
    - `unknown` : scheduler nunca inicializado (request muy temprano post-startup)
    """
    scheduler = peek_scheduler()
    if scheduler is None:
        return {
            "status": "unknown",
            "detail": "No inicializado",
            "next_run_time": None,
        }
    if not scheduler.running:
        return {
            "status": "warning",
            "detail": "Detenido",
            "next_run_time": None,
        }
    try:
        job = scheduler.get_job(BIWEEKLY_JOB_ID)
    except Exception as exc:
        return {
            "status": "unknown",
            "detail": f"Error consultando job: {exc}",
            "next_run_time": None,
        }
    if job is None:
        return {
            "status": "warning",
            "detail": "Job no registrado",
            "next_run_time": None,
        }
    next_run_time: datetime | None = getattr(job, "next_run_time", None)
    if next_run_time is None:
        return {
            "status": "warning",
            "detail": "Sin próximo run",
            "next_run_time": None,
        }
    return {
        "status": "ok",
        "detail": next_run_time.strftime("%Y-%m-%d %H:%M"),
        "next_run_time": next_run_time,
    }


def setup_scheduler() -> AsyncIOScheduler:
    """Registra los jobs base. Se invoca al startup de FastAPI."""
    from app.jobs.cycle_generation_job import run_cycle_generation_job

    scheduler = get_scheduler()
    scheduler.add_job(
        run_cycle_generation_job,
        trigger=CronTrigger(day="1,16", hour=7, minute=0),
        id=BIWEEKLY_JOB_ID,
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
