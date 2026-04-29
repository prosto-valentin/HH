"""scheduler.py — APScheduler, запуски по расписанию"""
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from core.config import settings

scheduler = AsyncIOScheduler(timezone="Europe/Moscow")


def setup_scheduler():
    from core.database import async_session_factory
    from core.orchestrator import run_scan

    async def scheduled_scan():
        async with async_session_factory() as session:
            await run_scan(session, trigger="scheduled")

    for time_str in settings.schedule_list:
        try:
            hour, minute = time_str.strip().split(":")
            scheduler.add_job(
                scheduled_scan,
                CronTrigger(hour=int(hour), minute=int(minute)),
                id=f"scan_{time_str.replace(':','')}",
                replace_existing=True,
            )
        except Exception as e:
            print(f"[scheduler] Ошибка задачи {time_str}: {e}")
    scheduler.start()
    return scheduler
