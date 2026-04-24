import csv
import io

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse

from app.deps import CurrentUser, DbDep
from app.schemas.analytics import (
    CompanyStat,
    LabeledCount,
    MissingSkill,
    MonthlyTrend,
    RegionStat,
    SalaryBucket,
    SalaryBySkill,
    SalaryCalcResult,
    SkillCard,
    SkillCompareItem,
    SkillCount,
    SkillGapResult,
    SkillGroup,
    Summary,
    TrendingSkill,
)
from app.services.analytics import (
    get_company_stats,
    get_employment_distribution,
    get_experience_distribution,
    get_monthly_trends,
    get_region_stats,
    get_salary_by_skill,
    get_salary_calc,
    get_salary_histogram,
    get_skill_breakdown,
    get_skill_card,
    get_skill_gap,
    get_skills_compare,
    get_summary,
    get_top_skills,
    get_trending_skills,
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


@router.get("/salary-histogram", response_model=list[SalaryBucket])
async def salary_histogram(
    db: DbDep,
    current_user: CurrentUser,
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
    region: str | None = Query(default=None),
    experience: str | None = Query(default=None),
    employment: str | None = Query(default=None),
):
    return await get_salary_histogram(db, source, region, experience, employment)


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


@router.get("/skills/compare", response_model=list[SkillCompareItem])
async def compare_skills(
    db: DbDep,
    current_user: CurrentUser,
    skills: str = Query(description="Навыки через запятую, например: Python,Go,Java"),
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
):
    from fastapi import HTTPException
    skill_list = [s.strip() for s in skills.split(",") if s.strip()]
    if len(skill_list) < 2:
        raise HTTPException(status_code=400, detail="Укажите минимум 2 навыка через запятую")
    if len(skill_list) > 8:
        raise HTTPException(status_code=400, detail="Максимум 8 навыков за один запрос")
    return await get_skills_compare(db, skill_list, source)


@router.get("/skills/trending", response_model=list[TrendingSkill])
async def trending_skills(
    db: DbDep,
    current_user: CurrentUser,
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
    limit: int = Query(15, le=30),
):
    return await get_trending_skills(db, source, limit)


@router.get("/skill/{skill_name}", response_model=SkillCard)
async def skill_card(
    skill_name: str,
    db: DbDep,
    current_user: CurrentUser,
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
):
    from fastapi import HTTPException
    from app.services.skill_taxonomy import SKILL_CATEGORY_MAP
    if skill_name not in SKILL_CATEGORY_MAP:
        raise HTTPException(status_code=404, detail=f"Skill '{skill_name}' not found in taxonomy")
    return await get_skill_card(db, skill_name, source)


@router.get("/summary", response_model=Summary)
async def summary(
    db: DbDep,
    current_user: CurrentUser,
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
):
    return await get_summary(db, source)


@router.get("/export.csv")
async def export_csv(
    db: DbDep,
    current_user: CurrentUser,
    source: str = Query(default="all", pattern="^(all|hh|telegram)$"),
    category: str | None = Query(default=None),
    region: str | None = Query(default=None),
    experience: str | None = Query(default=None),
    employment: str | None = Query(default=None),
):
    skills = await get_top_skills(db, limit=50, source=source, category=category,
                                  region=region, experience=experience, employment=employment)
    salaries = await get_salary_by_skill(db, limit=50, source=source, category=category,
                                         region=region, experience=experience, employment=employment)
    salary_map = {row["skill"]: row for row in salaries}

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "skill", "vacancy_count", "avg_salary_kzt", "median_salary_kzt",
        "min_salary_kzt", "max_salary_kzt", "salary_vacancy_count",
    ])
    for row in skills:
        skill = row["skill"]
        sal = salary_map.get(skill, {})
        writer.writerow([
            skill,
            row["count"],
            sal.get("avg_salary_kzt", ""),
            sal.get("median_salary_kzt", ""),
            sal.get("min_salary_kzt", ""),
            sal.get("max_salary_kzt", ""),
            sal.get("vacancy_count", ""),
        ])

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=it_market_kz.csv"},
    )


@router.get("/salary-calc", response_model=SalaryCalcResult | None)
async def salary_calc(
    db: DbDep,
    current_user: CurrentUser,
    skill: str = Query(..., description="Навык / технология"),
    experience: str | None = Query(default=None),
    region: str | None = Query(default=None),
    source: str | None = Query(default=None),
):
    return await get_salary_calc(db, skill=skill, source=source, experience=experience, region=region)


@router.post("/skill-gap", response_model=SkillGapResult)
async def skill_gap(
    db: DbDep,
    current_user: CurrentUser,
    skills: list[str],
    source: str | None = Query(default=None),
):
    cleaned = [s.strip() for s in skills if s.strip()]
    if not cleaned:
        return SkillGapResult(total_vacancies=0, matched_vacancies=0, match_pct=0.0, missing_skills=[])
    return await get_skill_gap(db, user_skills=cleaned, source=source)
