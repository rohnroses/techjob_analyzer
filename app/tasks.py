import asyncio
import logging
from datetime import datetime, timezone
from uuid import UUID

from celery import Celery
from celery.exceptions import SoftTimeLimitExceeded
from celery.schedules import crontab
from celery.signals import worker_process_init, worker_process_shutdown
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.cache import cache_clear_pattern
from app.core.config import settings

logger = logging.getLogger(__name__)

celery_app = Celery("tasks", broker=settings.REDIS_URL, backend=settings.REDIS_URL)

celery_app.conf.beat_schedule = {
    "parse-hh-daily": {
        "task": "app.tasks.run_parse",
        "schedule": crontab(hour=0, minute=0),
    },
    "parse-tg-twice-daily": {
        "task": "app.tasks.run_tg_parse",
        "schedule": crontab(minute=0, hour="0,12"),
    },
    "cleanup-old-vacancies": {
        "task": "app.tasks.run_cleanup",
        "schedule": crontab(hour=1, minute=0),
    },
}
celery_app.conf.timezone = "Asia/Almaty"

_worker_loop: asyncio.AbstractEventLoop | None = None


@worker_process_init.connect
def init_worker_loop(**kwargs):
    global _worker_loop
    _worker_loop = asyncio.new_event_loop()
    asyncio.set_event_loop(_worker_loop)


@worker_process_shutdown.connect
def shutdown_worker_loop(**kwargs):
    global _worker_loop
    if _worker_loop and not _worker_loop.is_closed():
        _worker_loop.close()


def _run(coro):
    if _worker_loop is None:
        raise RuntimeError("Worker event loop not initialized — _run() called outside a Celery worker process")
    return _worker_loop.run_until_complete(coro)


@celery_app.task(name="app.tasks.run_parse", soft_time_limit=1800, time_limit=2100)
def run_parse():
    try:
        _run(_parse())
    except SoftTimeLimitExceeded:
        _run(_fail_all_running("hh", "HH parse exceeded time limit (30 min)"))
        raise


@celery_app.task(name="app.tasks.run_tg_parse", soft_time_limit=3600, time_limit=3900)
def run_tg_parse():
    try:
        _run(_parse_tg())
    except SoftTimeLimitExceeded:
        _run(_fail_all_running("telegram", "TG parse exceeded time limit (60 min)"))
        raise


@celery_app.task(name="app.tasks.run_parse_with_id", soft_time_limit=1800, time_limit=2100)
def run_parse_with_id(run_id: str):
    try:
        _run(_parse(run_id=UUID(run_id)))
    except SoftTimeLimitExceeded:
        _run(_fail_run(UUID(run_id), "HH parse exceeded time limit (30 min)"))
        raise


@celery_app.task(name="app.tasks.run_tg_parse_with_id", soft_time_limit=3600, time_limit=3900)
def run_tg_parse_with_id(run_id: str):
    try:
        _run(_parse_tg(run_id=UUID(run_id)))
    except SoftTimeLimitExceeded:
        _run(_fail_run(UUID(run_id), "TG parse exceeded time limit (60 min)"))
        raise


async def _fail_all_running(parse_type: str, error: str) -> None:
    from app.core.db import CelerySessionLocal as SessionLocal
    from app.models.parse_run import ParseRun

    async with SessionLocal() as db:
        await db.execute(
            update(ParseRun)
            .where(ParseRun.status == "running", ParseRun.parse_type == parse_type)
            .values(status="failed", finished_at=datetime.now(timezone.utc), error=error)
        )
        await db.commit()


async def _acquire_parse_run(parse_type: str) -> UUID | None:
    from app.core.cache import get_redis
    from app.core.db import CelerySessionLocal as SessionLocal
    from app.models.parse_run import ParseRun

    # Redis NX lock makes the check-then-insert atomic across Celery workers.
    # TTL=30s covers the DB transaction; released in finally regardless of outcome.
    redis = get_redis()
    lock_key = f"parse_acquire_lock:{parse_type}"
    acquired = await redis.set(lock_key, "1", nx=True, ex=30)
    if not acquired:
        logger.info("Skipping %s parse: another worker is currently acquiring a run", parse_type)
        return None

    try:
        async with SessionLocal() as db:
            running_result = await db.execute(
                select(ParseRun)
                .where(ParseRun.status == "running", ParseRun.parse_type == parse_type)
                .order_by(ParseRun.started_at.desc())
            )
            running_runs = list(running_result.scalars())

            for stale_run in running_runs:
                if stale_run.started_at and (datetime.now(timezone.utc) - stale_run.started_at).total_seconds() > 3600:
                    stale_run.status = "failed"
                    stale_run.finished_at = datetime.now(timezone.utc)
                    stale_run.error = "Marked failed automatically: stale running parse"

            active_running = [run for run in running_runs if run.status == "running"]
            if active_running:
                await db.commit()
                return None

            run = ParseRun(parse_type=parse_type, status="running", started_at=datetime.now(timezone.utc))
            db.add(run)
            await db.commit()
            await db.refresh(run)
            return run.id
    finally:
        await redis.delete(lock_key)


async def _activate_requested_run(run_id: UUID, parse_type: str) -> bool:
    from app.core.cache import get_redis
    from app.core.db import CelerySessionLocal as SessionLocal
    from app.models.parse_run import ParseRun

    redis = get_redis()
    lock_key = f"parse_acquire_lock:{parse_type}"
    acquired = await redis.set(lock_key, "1", nx=True, ex=30)
    if not acquired:
        logger.info("Skipping %s parse activation for %s: another worker is acquiring a run", parse_type, run_id)
        return False

    try:
        async with SessionLocal() as db:
            requested_run = await db.get(ParseRun, run_id)
            if requested_run is None:
                logger.warning("Requested %s parse run %s does not exist", parse_type, run_id)
                return False

            running_result = await db.execute(
                select(ParseRun)
                .where(
                    ParseRun.status == "running",
                    ParseRun.parse_type == parse_type,
                    ParseRun.id != run_id,
                )
                .order_by(ParseRun.started_at.desc())
            )
            running_runs = list(running_result.scalars())

            now = datetime.now(timezone.utc)
            for stale_run in running_runs:
                if stale_run.started_at and (now - stale_run.started_at).total_seconds() > 3600:
                    stale_run.status = "failed"
                    stale_run.finished_at = now
                    stale_run.error = "Marked failed automatically: stale running parse"

            active_running = [run for run in running_runs if run.status == "running"]
            if active_running:
                requested_run.status = "failed"
                requested_run.finished_at = now
                requested_run.error = f"Another {parse_type} parse is already running"
                await db.commit()
                return False

            if requested_run.status not in {"pending", "running"}:
                await db.commit()
                return False

            requested_run.status = "running"
            requested_run.started_at = requested_run.started_at or now
            requested_run.finished_at = None
            requested_run.error = None
            await db.commit()
            return True
    finally:
        await redis.delete(lock_key)


async def _finish_parse_run(run_id: UUID, *, status: str, vacancies_fetched: int = 0, error: str | None = None) -> None:
    from app.core.db import CelerySessionLocal as SessionLocal
    from app.models.parse_run import ParseRun

    async with SessionLocal() as db:
        values: dict[str, object] = {
            "status": status,
            "finished_at": datetime.now(timezone.utc),
        }
        if status == "done":
            values["vacancies_fetched"] = vacancies_fetched
            values["error"] = None
        else:
            values["error"] = error

        await db.execute(update(ParseRun).where(ParseRun.id == run_id).values(**values))
        await db.commit()


UPSERT_BATCH_SIZE = 200


async def _upsert_vacancies(vacancies: list[dict]) -> None:
    from app.core.db import CelerySessionLocal as SessionLocal
    from app.models.vacancy import Vacancy

    async with SessionLocal() as db:
        for i in range(0, len(vacancies), UPSERT_BATCH_SIZE):
            batch = vacancies[i : i + UPSERT_BATCH_SIZE]
            # reset deleted_at when a vacancy reappears
            for row in batch:
                row.setdefault("deleted_at", None)
            stmt = pg_insert(Vacancy).values(batch).on_conflict_do_update(
                index_elements=["source", "source_id"],
                index_where=Vacancy.source_id.is_not(None),
                set_={
                    col: pg_insert(Vacancy).excluded[col]
                    for col in batch[0]
                    if col not in ("source_id", "source")
                },
            )
            await db.execute(stmt)
        await db.commit()
    await cache_clear_pattern("analytics:*")


async def _fail_run(run_id: UUID, error: str) -> None:
    await _finish_parse_run(run_id, status="failed", error=error)


async def _parse(run_id: UUID | None = None):
    from app.services.hh import fetch_all_tech_vacancies

    if run_id is None:
        run_id = await _acquire_parse_run("hh")
        if run_id is None:
            logger.info("Skipping HH parse: another HH parse run is already active")
            return
    else:
        activated = await _activate_requested_run(run_id, "hh")
        if not activated:
            logger.info("Skipping HH parse run %s: it could not be activated", run_id)
            return

    try:
        vacancies = await fetch_all_tech_vacancies()
        for vacancy in vacancies:
            vacancy["source"] = "hh"
            vacancy["source_id"] = vacancy["hh_id"]
            vacancy["tg_channel"] = None
        await _upsert_vacancies(vacancies)
        await _soft_delete_closed_hh_vacancies({v["hh_id"] for v in vacancies if v.get("hh_id")})
        await _finish_parse_run(run_id, status="done", vacancies_fetched=len(vacancies))

    except Exception as e:
        await _finish_parse_run(run_id, status="failed", error=str(e))
        raise


async def _parse_tg(run_id: UUID | None = None):
    from app.services.tg_parser import fetch_tg_vacancies

    if run_id is None:
        run_id = await _acquire_parse_run("telegram")
        if run_id is None:
            logger.info("Skipping Telegram parse: another Telegram parse run is already active")
            return
    else:
        activated = await _activate_requested_run(run_id, "telegram")
        if not activated:
            logger.info("Skipping Telegram parse run %s: it could not be activated", run_id)
            return

    try:
        vacancies = await fetch_tg_vacancies()
        await _upsert_vacancies(vacancies)
        await _soft_delete_irrelevant_tg_vacancies()
        await _finish_parse_run(run_id, status="done", vacancies_fetched=len(vacancies))
    except Exception as e:
        await _finish_parse_run(run_id, status="failed", error=str(e))
        raise


VACANCY_TTL_DAYS = 60
HH_SOFT_DELETE_WINDOW_DAYS = 60


async def _soft_delete_closed_hh_vacancies(fresh_hh_ids: set[str]) -> None:
    """Mark HH vacancies as deleted if they weren't returned in the latest scrape."""
    from datetime import timedelta

    from app.core.db import CelerySessionLocal as SessionLocal
    from app.models.vacancy import Vacancy

    if not fresh_hh_ids:
        return

    cutoff = datetime.now(timezone.utc) - timedelta(days=HH_SOFT_DELETE_WINDOW_DAYS)
    now = datetime.now(timezone.utc)

    async with SessionLocal() as db:
        # fetch active HH vacancies published recently enough to still be on HH
        rows = await db.execute(
            select(Vacancy.id, Vacancy.hh_id).where(
                Vacancy.source == "hh",
                Vacancy.hh_id.is_not(None),
                Vacancy.deleted_at.is_(None),
                Vacancy.published_at >= cutoff,
            )
        )
        to_close = [row.id for row in rows if row.hh_id not in fresh_hh_ids]
        if to_close:
            await db.execute(
                update(Vacancy).where(Vacancy.id.in_(to_close)).values(deleted_at=now)
            )
            await db.commit()
            logger.info("Soft-deleted %d closed HH vacancies", len(to_close))


async def _soft_delete_irrelevant_tg_vacancies() -> None:
    from app.core.db import CelerySessionLocal as SessionLocal
    from app.models.vacancy import Vacancy
    from app.services.tg_parser import _is_relevant_tg_vacancy

    now = datetime.now(timezone.utc)

    async with SessionLocal() as db:
        rows = await db.execute(
            select(Vacancy.id, Vacancy.title, Vacancy.skills).where(
                Vacancy.source == "telegram",
                Vacancy.deleted_at.is_(None),
            )
        )
        to_close = [
            row.id
            for row in rows
            if not _is_relevant_tg_vacancy(row.title or "", list(row.skills or []))
        ]
        if to_close:
            await db.execute(
                update(Vacancy).where(Vacancy.id.in_(to_close)).values(deleted_at=now)
            )
            await db.commit()
            await cache_clear_pattern("analytics:*")
            logger.info("Soft-deleted %d irrelevant Telegram vacancies", len(to_close))


async def _cleanup_old_vacancies() -> int:
    """Soft-delete vacancies older than TTL that are still marked active."""
    from datetime import timedelta

    from app.core.db import CelerySessionLocal as SessionLocal
    from app.models.vacancy import Vacancy

    cutoff = datetime.now(timezone.utc) - timedelta(days=VACANCY_TTL_DAYS)
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        result = await db.execute(
            update(Vacancy)
            .where(Vacancy.published_at < cutoff, Vacancy.deleted_at.is_(None))
            .values(deleted_at=now)
        )
        await db.commit()
    marked = result.rowcount
    if marked:
        await cache_clear_pattern("analytics:*")
        logger.info("Cleanup: soft-deleted %d vacancies older than %d days", marked, VACANCY_TTL_DAYS)
    return marked


@celery_app.task(name="app.tasks.run_cleanup")
def run_cleanup():
    _run(_cleanup_old_vacancies())
