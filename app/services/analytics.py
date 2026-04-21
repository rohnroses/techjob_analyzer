from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.vacancy import Vacancy
from app.services.skill_taxonomy import CATEGORY_ORDER, SKILL_CATEGORY_LABELS, get_category_skills, get_skill_category
from app.services.value_labels import employment_label, experience_label


def _salary_case_sql() -> str:
    return """
        CASE
            WHEN currency = 'KZT' THEN (COALESCE(salary_from, salary_to) + COALESCE(salary_to, salary_from)) / 2.0
            WHEN currency = 'USD' THEN (COALESCE(salary_from, salary_to) + COALESCE(salary_to, salary_from)) / 2.0 * 450
            WHEN currency = 'RUR' THEN (COALESCE(salary_from, salary_to) + COALESCE(salary_to, salary_from)) / 2.0 * 2.2
            ELSE NULL
        END
    """


def _build_vacancy_filters(
    *,
    source: str | None = None,
    region: str | None = None,
    skill: str | None = None,
    category: str | None = None,
    experience: str | None = None,
    employment: str | None = None,
) -> tuple[str, dict]:
    clauses: list[str] = []
    params: dict = {}

    if source and source != "all":
        clauses.append("AND source = :source")
        params["source"] = source
    if region:
        clauses.append("AND area_name = :region")
        params["region"] = region
    if experience:
        clauses.append("AND experience = :experience")
        params["experience"] = experience
    if employment:
        clauses.append("AND employment = :employment")
        params["employment"] = employment
    if skill:
        clauses.append("AND skills IS NOT NULL AND :skill = ANY(skills)")
        params["skill"] = skill
    if category:
        category_skills = get_category_skills(category)
        if category_skills:
            clauses.append(
                "AND skills IS NOT NULL AND EXISTS ("
                "SELECT 1 FROM unnest(skills) AS category_skill "
                "WHERE category_skill = ANY(:category_skills)"
                ")"
            )
            params["category_skills"] = category_skills

    return "\n          ".join(clauses), params


async def _fetch_skill_counts(
    db: AsyncSession,
    *,
    source: str | None = None,
    region: str | None = None,
    experience: str | None = None,
    employment: str | None = None,
) -> list[dict]:
    filters_sql, params = _build_vacancy_filters(
        source=source,
        region=region,
        experience=experience,
        employment=employment,
    )
    stmt = text(f"""
        SELECT skill, COUNT(*) as count
        FROM vacancies, unnest(skills) as skill
        WHERE skill IS NOT NULL AND skill != ''
          {filters_sql}
        GROUP BY skill
        ORDER BY count DESC
    """)
    result = await db.execute(stmt, params)
    return [{"skill": row.skill, "count": row.count} for row in result]


async def _fetch_salary_rows(
    db: AsyncSession,
    *,
    source: str | None = None,
    region: str | None = None,
    experience: str | None = None,
    employment: str | None = None,
) -> list[dict]:
    filters_sql, params = _build_vacancy_filters(
        source=source,
        region=region,
        experience=experience,
        employment=employment,
    )
    stmt = text(f"""
        SELECT
            skill,
            ROUND(AVG(
                {_salary_case_sql()}
            )) as avg_salary_kzt,
            COUNT(*) as vacancy_count
        FROM vacancies, unnest(skills) as skill
        WHERE (salary_from IS NOT NULL OR salary_to IS NOT NULL)
          AND skill IS NOT NULL AND skill != ''
          {filters_sql}
        GROUP BY skill
        HAVING COUNT(*) >= 5
        ORDER BY avg_salary_kzt DESC NULLS LAST
    """)
    result = await db.execute(stmt, params)
    return [
        {
            "skill": row.skill,
            "avg_salary_kzt": int(row.avg_salary_kzt or 0),
            "vacancy_count": row.vacancy_count,
        }
        for row in result
    ]


def _filter_by_category(rows: list[dict], category: str | None) -> list[dict]:
    if not category:
        return rows
    return [row for row in rows if get_skill_category(row["skill"]) == category]


async def get_top_skills(
    db: AsyncSession,
    limit: int = 20,
    source: str | None = None,
    category: str | None = None,
    region: str | None = None,
    experience: str | None = None,
    employment: str | None = None,
) -> list[dict]:
    rows = await _fetch_skill_counts(
        db,
        source=source,
        region=region,
        experience=experience,
        employment=employment,
    )
    return _filter_by_category(rows, category)[:limit]


async def get_skill_breakdown(
    db: AsyncSession,
    limit_per_category: int = 8,
    source: str | None = None,
    region: str | None = None,
    experience: str | None = None,
    employment: str | None = None,
) -> list[dict]:
    rows = await _fetch_skill_counts(
        db,
        source=source,
        region=region,
        experience=experience,
        employment=employment,
    )
    groups: list[dict] = []

    for category in CATEGORY_ORDER:
        items = [row for row in rows if get_skill_category(row["skill"]) == category][:limit_per_category]
        if not items:
            continue
        groups.append(
            {
                "category": category,
                "label": SKILL_CATEGORY_LABELS[category],
                "items": items,
            }
        )

    return groups


async def get_salary_by_skill(
    db: AsyncSession,
    limit: int = 15,
    source: str | None = None,
    category: str | None = None,
    region: str | None = None,
    experience: str | None = None,
    employment: str | None = None,
) -> list[dict]:
    rows = await _fetch_salary_rows(
        db,
        source=source,
        region=region,
        experience=experience,
        employment=employment,
    )
    return _filter_by_category(rows, category)[:limit]


async def get_monthly_trends(
    db: AsyncSession,
    source: str | None = None,
    region: str | None = None,
    skill: str | None = None,
    category: str | None = None,
    experience: str | None = None,
    employment: str | None = None,
) -> list[dict]:
    filters_sql, params = _build_vacancy_filters(
        source=source,
        region=region,
        skill=skill,
        category=category,
        experience=experience,
        employment=employment,
    )
    stmt = text(f"""
        SELECT
            TO_CHAR(DATE_TRUNC('month', published_at), 'YYYY-MM') as month,
            COUNT(*) as count
        FROM vacancies
        WHERE published_at IS NOT NULL
          AND published_at >= NOW() - INTERVAL '12 months'
          {filters_sql}
        GROUP BY DATE_TRUNC('month', published_at)
        ORDER BY DATE_TRUNC('month', published_at)
    """)
    result = await db.execute(stmt, params)
    return [{"month": row.month, "count": row.count} for row in result]


async def get_region_stats(
    db: AsyncSession,
    limit: int = 12,
    source: str | None = None,
    skill: str | None = None,
    category: str | None = None,
    experience: str | None = None,
    employment: str | None = None,
) -> list[dict]:
    filters_sql, params = _build_vacancy_filters(
        source=source,
        skill=skill,
        category=category,
        experience=experience,
        employment=employment,
    )
    stmt = text(f"""
        SELECT
            COALESCE(area_name, 'Не указано') as region,
            COUNT(*) as vacancy_count,
            COUNT(*) FILTER (WHERE salary_from IS NOT NULL OR salary_to IS NOT NULL) as with_salary,
            COUNT(*) FILTER (WHERE salary_from IS NULL AND salary_to IS NULL) as without_salary,
            ROUND(AVG({_salary_case_sql()})) as avg_salary_kzt
        FROM vacancies
        WHERE 1 = 1
          {filters_sql}
        GROUP BY COALESCE(area_name, 'Не указано')
        ORDER BY vacancy_count DESC, region
        LIMIT :limit
    """)
    result = await db.execute(stmt, {**params, "limit": limit})
    return [
        {
            "region": row.region,
            "vacancy_count": row.vacancy_count,
            "with_salary": row.with_salary,
            "without_salary": row.without_salary,
            "avg_salary_kzt": int(row.avg_salary_kzt or 0),
        }
        for row in result
    ]


async def get_experience_distribution(
    db: AsyncSession,
    source: str | None = None,
    region: str | None = None,
    skill: str | None = None,
    category: str | None = None,
    employment: str | None = None,
) -> list[dict]:
    filters_sql, params = _build_vacancy_filters(
        source=source,
        region=region,
        skill=skill,
        category=category,
        employment=employment,
    )
    stmt = text(f"""
        SELECT experience, COUNT(*) as count
        FROM vacancies
        WHERE 1 = 1
          {filters_sql}
        GROUP BY experience
        ORDER BY count DESC
    """)
    result = await db.execute(stmt, params)
    return [{"label": experience_label(row.experience), "count": row.count} for row in result]


async def get_employment_distribution(
    db: AsyncSession,
    source: str | None = None,
    region: str | None = None,
    skill: str | None = None,
    category: str | None = None,
    experience: str | None = None,
) -> list[dict]:
    filters_sql, params = _build_vacancy_filters(
        source=source,
        region=region,
        skill=skill,
        category=category,
        experience=experience,
    )
    stmt = text(f"""
        SELECT employment, COUNT(*) as count
        FROM vacancies
        WHERE 1 = 1
          {filters_sql}
        GROUP BY employment
        ORDER BY count DESC
    """)
    result = await db.execute(stmt, params)
    return [{"label": employment_label(row.employment), "count": row.count} for row in result]


async def get_company_stats(
    db: AsyncSession,
    limit: int = 12,
    source: str | None = None,
    region: str | None = None,
    skill: str | None = None,
    category: str | None = None,
    experience: str | None = None,
    employment: str | None = None,
) -> list[dict]:
    filters_sql, params = _build_vacancy_filters(
        source=source,
        region=region,
        skill=skill,
        category=category,
        experience=experience,
        employment=employment,
    )
    stmt = text(f"""
        SELECT
            COALESCE(company, 'Не указано') as company,
            COUNT(*) as vacancy_count,
            COUNT(*) FILTER (WHERE salary_from IS NOT NULL OR salary_to IS NOT NULL) as with_salary,
            COUNT(*) FILTER (WHERE salary_from IS NULL AND salary_to IS NULL) as without_salary,
            ROUND(AVG({_salary_case_sql()})) as avg_salary_kzt
        FROM vacancies
        WHERE 1 = 1
          {filters_sql}
        GROUP BY COALESCE(company, 'Не указано')
        HAVING COUNT(*) >= 2
        ORDER BY vacancy_count DESC, company
        LIMIT :limit
    """)
    result = await db.execute(stmt, {**params, "limit": limit})
    return [
        {
            "company": row.company,
            "vacancy_count": row.vacancy_count,
            "with_salary": row.with_salary,
            "without_salary": row.without_salary,
            "avg_salary_kzt": int(row.avg_salary_kzt or 0),
        }
        for row in result
    ]


async def get_summary(db: AsyncSession, source: str | None = None) -> dict:
    total_stmt = select(func.count()).select_from(Vacancy)
    salary_stmt = select(func.count()).select_from(Vacancy).where(
        (Vacancy.salary_from.isnot(None)) | (Vacancy.salary_to.isnot(None))
    )
    if source and source != "all":
        total_stmt = total_stmt.where(Vacancy.source == source)
        salary_stmt = salary_stmt.where(Vacancy.source == source)

    total = await db.execute(total_stmt)
    with_salary = await db.execute(
        salary_stmt
    )
    hh_total = await db.execute(
        select(func.count()).select_from(Vacancy).where(Vacancy.source == "hh")
    )
    tg_total = await db.execute(
        select(func.count()).select_from(Vacancy).where(Vacancy.source == "telegram")
    )
    return {
        "total_vacancies": total.scalar(),
        "with_salary": with_salary.scalar(),
        "hh_vacancies": hh_total.scalar(),
        "telegram_vacancies": tg_total.scalar(),
    }
