import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, func, or_, select

from app.core.pagination import Page, PageParams
from app.deps import CurrentUser, DbDep
from app.models.vacancy import Vacancy
from app.schemas.vacancies import VacancyOut

router = APIRouter(prefix="/vacancies", tags=["vacancies"])


@router.get("", response_model=Page[VacancyOut])
async def list_vacancies(
    db: DbDep,
    current_user: CurrentUser,
    params: Annotated[PageParams, Depends()],
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
    region: str | None = Query(default=None),
    skill: str | None = Query(default=None),
    experience: str | None = Query(default=None),
    employment: str | None = Query(default=None),
    search: str | None = Query(default=None, description="Поиск по названию и компании"),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    with_salary: bool | None = Query(default=None),
):
    filters = [Vacancy.deleted_at.is_(None)]
    if source and source != "all":
        filters.append(Vacancy.source == source)
    if region:
        filters.append(Vacancy.area_name == region)
    if experience:
        filters.append(Vacancy.experience == experience)
    if employment:
        filters.append(Vacancy.employment == employment)
    if skill:
        filters.append(Vacancy.skills.any(skill))
    if search:
        pattern = f"%{search}%"
        filters.append(or_(Vacancy.title.ilike(pattern), Vacancy.company.ilike(pattern)))
    if date_from:
        filters.append(Vacancy.published_at >= date_from)
    if date_to:
        filters.append(Vacancy.published_at <= date_to)
    if with_salary is True:
        filters.append(or_(Vacancy.salary_from.isnot(None), Vacancy.salary_to.isnot(None)))
    elif with_salary is False:
        filters.append(and_(Vacancy.salary_from.is_(None), Vacancy.salary_to.is_(None)))

    where = and_(*filters) if filters else True

    total_result = await db.execute(select(func.count()).select_from(Vacancy).where(where))
    total = total_result.scalar()

    items_result = await db.execute(
        select(Vacancy)
        .where(where)
        .order_by(Vacancy.published_at.desc().nullslast())
        .offset(params.offset)
        .limit(params.size)
    )
    items = list(items_result.scalars())
    return Page.create(items, total, params)


@router.get("/{vacancy_id}", response_model=VacancyOut)
async def get_vacancy(vacancy_id: str, db: DbDep, current_user: CurrentUser):
    try:
        uid = uuid.UUID(vacancy_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid vacancy id")

    result = await db.execute(
        select(Vacancy).where(Vacancy.id == uid, Vacancy.deleted_at.is_(None))
    )
    vacancy = result.scalar_one_or_none()
    if not vacancy:
        raise HTTPException(status_code=404, detail="Vacancy not found")
    return vacancy
