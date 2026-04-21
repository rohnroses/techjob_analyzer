from fastapi import APIRouter, Query

from app.deps import CurrentUser, DbDep
from app.schemas.analytics import CompanyStat, LabeledCount, MonthlyTrend, RegionStat, SalaryBySkill, SkillCount, SkillGroup, Summary
from app.services.analytics import (
    get_company_stats,
    get_employment_distribution,
    get_experience_distribution,
    get_monthly_trends,
    get_region_stats,
    get_salary_by_skill,
    get_skill_breakdown,
    get_summary,
    get_top_skills,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/skills", response_model=list[SkillCount])
async def top_skills(
    db: DbDep,
    current_user: CurrentUser,
    limit: int = Query(20, le=50),
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
    category: str | None = Query(default=None),
    region: str | None = Query(default=None),
    experience: str | None = Query(default=None),
    employment: str | None = Query(default=None),
):
    return await get_top_skills(db, limit, source, category, region, experience, employment)


@router.get("/skills-breakdown", response_model=list[SkillGroup])
async def skill_breakdown(
    db: DbDep,
    current_user: CurrentUser,
    limit_per_category: int = Query(8, le=15),
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
    region: str | None = Query(default=None),
    experience: str | None = Query(default=None),
    employment: str | None = Query(default=None),
):
    return await get_skill_breakdown(db, limit_per_category, source, region, experience, employment)


@router.get("/salaries", response_model=list[SalaryBySkill])
async def salary_by_skill(
    db: DbDep,
    current_user: CurrentUser,
    limit: int = Query(15, le=30),
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
    category: str | None = Query(default=None),
    region: str | None = Query(default=None),
    experience: str | None = Query(default=None),
    employment: str | None = Query(default=None),
):
    return await get_salary_by_skill(db, limit, source, category, region, experience, employment)


@router.get("/trends", response_model=list[MonthlyTrend])
async def monthly_trends(
    db: DbDep,
    current_user: CurrentUser,
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
    region: str | None = Query(default=None),
    skill: str | None = Query(default=None),
    category: str | None = Query(default=None),
    experience: str | None = Query(default=None),
    employment: str | None = Query(default=None),
):
    return await get_monthly_trends(db, source, region, skill, category, experience, employment)


@router.get("/regions", response_model=list[RegionStat])
async def regions(
    db: DbDep,
    current_user: CurrentUser,
    limit: int = Query(12, le=30),
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
    skill: str | None = Query(default=None),
    category: str | None = Query(default=None),
    experience: str | None = Query(default=None),
    employment: str | None = Query(default=None),
):
    return await get_region_stats(db, limit, source, skill, category, experience, employment)


@router.get("/experience", response_model=list[LabeledCount])
async def experience_distribution(
    db: DbDep,
    current_user: CurrentUser,
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
    region: str | None = Query(default=None),
    skill: str | None = Query(default=None),
    category: str | None = Query(default=None),
    employment: str | None = Query(default=None),
):
    return await get_experience_distribution(db, source, region, skill, category, employment)


@router.get("/employment", response_model=list[LabeledCount])
async def employment_distribution(
    db: DbDep,
    current_user: CurrentUser,
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
    region: str | None = Query(default=None),
    skill: str | None = Query(default=None),
    category: str | None = Query(default=None),
    experience: str | None = Query(default=None),
):
    return await get_employment_distribution(db, source, region, skill, category, experience)


@router.get("/companies", response_model=list[CompanyStat])
async def companies(
    db: DbDep,
    current_user: CurrentUser,
    limit: int = Query(12, le=30),
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
    region: str | None = Query(default=None),
    skill: str | None = Query(default=None),
    category: str | None = Query(default=None),
    experience: str | None = Query(default=None),
    employment: str | None = Query(default=None),
):
    return await get_company_stats(db, limit, source, region, skill, category, experience, employment)


@router.get("/summary", response_model=Summary)
async def summary(
    db: DbDep,
    current_user: CurrentUser,
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
):
    return await get_summary(db, source)
