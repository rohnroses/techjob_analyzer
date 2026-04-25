import asyncio
import json
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, select

from app.deps import AdminUser, DbDep
from app.core.db import SessionLocal
from app.models import ParseRun
from app.schemas.parser import ParseRunOut, TriggerResponse

router = APIRouter(prefix="/parser", tags=["parser"])

STREAM_POLL_INTERVAL = 3  # секунды между проверками
STREAM_TIMEOUT = 7200     # максимум 2 часа


@router.get("/runs", response_model=list[ParseRunOut])
async def get_runs(db: DbDep, admin: AdminUser):
    result = await db.execute(select(ParseRun).order_by(desc(ParseRun.datetime_created)).limit(20))
    return result.scalars().all()


@router.post("/trigger/{parse_type}", response_model=TriggerResponse)
async def trigger_parse(parse_type: str, admin: AdminUser, db: DbDep):
    if parse_type not in ("hh", "telegram"):
        raise HTTPException(status_code=400, detail="parse_type must be 'hh' or 'telegram'")

    from datetime import datetime, timezone
    from app.tasks import run_parse_with_id, run_tg_parse_with_id

    existing_run = await db.execute(
        select(ParseRun)
        .where(ParseRun.parse_type == parse_type, ParseRun.status == "running")
        .order_by(desc(ParseRun.started_at))
        .limit(1)
    )
    if existing_run.scalar_one_or_none():
        raise HTTPException(status_code=409, detail=f"{parse_type} parse is already running")

    run = ParseRun(
        parse_type=parse_type,
        status="pending",
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    run_id_str = str(run.id)
    try:
        if parse_type == "hh":
            task = run_parse_with_id.delay(run_id_str)
        else:
            task = run_tg_parse_with_id.delay(run_id_str)
    except Exception as exc:
        run.status = "failed"
        run.finished_at = datetime.now(timezone.utc)
        run.error = f"Failed to enqueue parse task: {exc}"
        await db.commit()
        raise HTTPException(status_code=503, detail="Failed to enqueue parse task")

    return TriggerResponse(task_id=task.id, run_id=run.id, status="queued")


@router.get("/runs/{run_id}/stream")
async def stream_run_status(run_id: str, admin: AdminUser):
    try:
        uid = uuid.UUID(run_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid run_id")

    async def generator():
        elapsed = 0
        try:
            while elapsed < STREAM_TIMEOUT:
                async with SessionLocal() as db:
                    result = await db.execute(select(ParseRun).where(ParseRun.id == uid))
                    run = result.scalar_one_or_none()

                if not run:
                    yield f"data: {json.dumps({'error': 'run not found'})}\n\n"
                    return

                payload = {
                    "status": run.status,
                    "elapsed": elapsed,
                    "vacancies_fetched": run.vacancies_fetched,
                    "error": run.error,
                }
                yield f"data: {json.dumps(payload)}\n\n"

                if run.status in ("done", "failed"):
                    return

                await asyncio.sleep(STREAM_POLL_INTERVAL)
                elapsed += STREAM_POLL_INTERVAL

            yield f"data: {json.dumps({'status': 'timeout', 'elapsed': elapsed})}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
    )
