from fastapi import APIRouter
from sqlalchemy import desc, select

from app.deps import CurrentUser, DbDep
from app.models import ParseRun
from app.schemas.parser import ParseRunOut, TriggerResponse
from app.tasks import run_parse

router = APIRouter(prefix="/parser", tags=["parser"])


@router.post("/run", response_model=TriggerResponse, status_code=202)
async def trigger_parse(db: DbDep, current_user: CurrentUser):
    running = await db.execute(select(ParseRun).where(ParseRun.status == "running").limit(1))
    if running.scalar_one_or_none():
        return TriggerResponse(task_id="", status="running")
    task = run_parse.delay()
    return TriggerResponse(task_id=task.id, status="queued")


@router.get("/runs", response_model=list[ParseRunOut])
async def get_runs(db: DbDep, current_user: CurrentUser):
    result = await db.execute(select(ParseRun).order_by(desc(ParseRun.created_at)).limit(20))
    return result.scalars().all()
