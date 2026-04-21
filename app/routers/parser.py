from sqlalchemy import desc, select

from app.deps import CurrentUser, DbDep
from app.models import ParseRun
from app.schemas.parser import ParseRunOut
from fastapi import APIRouter

router = APIRouter(prefix="/parser", tags=["parser"])


@router.get("/runs", response_model=list[ParseRunOut])
async def get_runs(db: DbDep, current_user: CurrentUser):
    result = await db.execute(select(ParseRun).order_by(desc(ParseRun.datetime_created)).limit(20))
    return result.scalars().all()
