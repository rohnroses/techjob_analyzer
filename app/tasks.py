import asyncio
from datetime import datetime, timezone

from celery import Celery
from celery.schedules import crontab
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import settings

celery_app = Celery("tasks", broker=settings.REDIS_URL, backend=settings.REDIS_URL)

celery_app.conf.beat_schedule = {
    "parse-hh-daily": {
        "task": "app.tasks.run_parse",
        "schedule": crontab(hour=3, minute=0),
    },
}
celery_app.conf.timezone = "Asia/Almaty"


@celery_app.task(name="app.tasks.run_parse")
def run_parse():
    asyncio.run(_parse())


async def _parse():
    from app.core.db import SessionLocal
    from app.models.parse_run import ParseRun
    from app.models.vacancy import Vacancy
    from app.services.hh import fetch_all_tech_vacancies

    async with SessionLocal() as db:
        running_result = await db.execute(
            select(ParseRun).where(ParseRun.status == "running").order_by(ParseRun.started_at.desc())
        )
        running_runs = list(running_result.scalars())

        for stale_run in running_runs:
            if stale_run.started_at and (datetime.now(timezone.utc) - stale_run.started_at).total_seconds() > 3600:
                stale_run.status = "failed"
                stale_run.finished_at = datetime.now(timezone.utc)
                stale_run.error = "Marked failed automatically: stale running parse"

        active_running = [
            run for run in running_runs
            if run.status == "running"
        ]
        if active_running:
            await db.commit()
            return

        run = ParseRun(status="running", started_at=datetime.now(timezone.utc))
        db.add(run)
        await db.commit()
        await db.refresh(run)
        run_id = run.id

    try:
        vacancies = await fetch_all_tech_vacancies()

        async with SessionLocal() as db:
            for v in vacancies:
                stmt = pg_insert(Vacancy).values(**v).on_conflict_do_update(
                    index_elements=["hh_id"],
                    set_={k: v[k] for k in v if k != "hh_id"},
                )
                await db.execute(stmt)
            await db.execute(
                update(ParseRun)
                .where(ParseRun.id == run_id)
                .values(
                    status="done",
                    finished_at=datetime.now(timezone.utc),
                    vacancies_fetched=len(vacancies),
                )
            )
            await db.commit()

    except Exception as e:
        async with SessionLocal() as db:
            await db.execute(
                update(ParseRun)
                .where(ParseRun.id == run_id)
                .values(status="failed", finished_at=datetime.now(timezone.utc), error=str(e))
            )
            await db.commit()
        raise
