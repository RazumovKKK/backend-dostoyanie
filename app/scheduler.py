"""Background scheduler (APScheduler) for periodic notification jobs."""

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.config import settings
from app.db.session import AsyncSessionLocal as async_session_maker
from app.services import notification_events

logger = logging.getLogger("scheduler")


async def _run(job_coro_factory, name: str):
    """Open a DB session and run the event, logging the result."""
    async with async_session_maker() as db:
        try:
            n = await job_coro_factory(db)
            logger.info("[job:%s] done, created=%s", name, n)
        except Exception as exc:  # noqa: BLE001
            logger.error("[job:%s] failed: %s", name, exc)


def build_scheduler() -> AsyncIOScheduler:
    sched = AsyncIOScheduler(timezone="Europe/Moscow")

    # tomorrow's lessons - every evening at 18:00
    sched.add_job(
        lambda: _run(notification_events.notify_lessons_tomorrow, "lessons_tomorrow"),
        CronTrigger(hour=18, minute=0), id="lessons_tomorrow", replace_existing=True,
    )
    # homework due-date reminder - every evening at 18:05
    sched.add_job(
        lambda: _run(notification_events.notify_homework_due, "homework_due"),
        CronTrigger(hour=18, minute=5), id="homework_due", replace_existing=True,
    )
    # remind admins to set up the academic year - daily at 09:00 (filtered to September internally)
    sched.add_job(
        lambda: _run(notification_events.notify_academic_year_setup, "academic_year_setup"),
        CronTrigger(hour=9, minute=0), id="academic_year_setup", replace_existing=True,
    )
    return sched


async def start_scheduler():
    if not settings.RUN_SCHEDULER:
        return None
    sched = build_scheduler()
    sched.start()
    logger.info("Scheduler started with jobs: %s", [j.id for j in sched.get_jobs()])
    return sched