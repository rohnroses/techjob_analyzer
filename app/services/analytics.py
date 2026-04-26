import asyncio
import hashlib
import json

from sqlalchemy import ARRAY, String, bindparam, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cache_get, cache_get_or_set, cache_set
from app.core.config import settings
from app.models.vacancy import Vacancy
from app.services.skill_taxonomy import CATEGORY_ORDER, SKILL_CATEGORY_LABELS, get_category_skills, get_skill_category
from app.services.value_labels import employment_label, experience_label

ANALYTICS_CACHE_TTL = 600  # 10 минут


def _salary_case_sql() -> str:
    usd = float(settings.CURRENCY_USD_TO_KZT)
    rub = float(settings.CURRENCY_RUB_TO_KZT)
    return f"""
        CASE
            WHEN currency = 'KZT' THEN (COALESCE(salary_from, salary_to) + COALESCE(salary_to, salary_from)) / 2.0
            WHEN currency = 'USD' THEN (COALESCE(salary_from, salary_to) + COALESCE(salary_to, salary_from)) / 2.0 * {usd:.6f}
            WHEN currency = 'RUR' THEN (COALESCE(salary_from, salary_to) + COALESCE(salary_to, salary_from)) / 2.0 * {rub:.6f}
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
    include_deleted: bool = False,
) -> tuple[str, dict]:
    # Trend/historical queries pass include_deleted=True so soft-deleted vacancies
    # stay in the analysis after their 60-day TTL expires.
    clauses: list[str] = [] if include_deleted else ["AND deleted_at IS NULL"]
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
        clauses.append(
            "AND skills IS NOT NULL AND EXISTS ("
            "SELECT 1 FROM unnest(skills) AS s WHERE lower(s) = lower(:skill)"
            ")"
        )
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


def _cache_key(fn_name: str, **kwargs) -> str:
    payload = json.dumps({"fn": fn_name, **kwargs}, sort_keys=True, default=str)
    return "analytics:" + hashlib.md5(payload.encode()).hexdigest()


async def _fetch_skill_counts(
    db: AsyncSession,
    *,
    source: str | None = None,
    region: str | None = None,
    experience: str | None = None,
    employment: str | None = None,
) -> list[dict]:
    key = _cache_key("skill_counts", source=source, region=region, experience=experience, employment=employment)

    async def fetch():
        filters_sql, params = _build_vacancy_filters(
            source=source, region=region, experience=experience, employment=employment,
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

    return await cache_get_or_set(key, fetch, ANALYTICS_CACHE_TTL)


async def _fetch_salary_rows(
    db: AsyncSession,
    *,
    source: str | None = None,
    region: str | None = None,
    experience: str | None = None,
    employment: str | None = None,
) -> list[dict]:
    key = _cache_key("salary_rows", source=source, region=region, experience=experience, employment=employment)

    async def fetch():
        filters_sql, params = _build_vacancy_filters(
            source=source, region=region, experience=experience, employment=employment,
        )
        stmt = text(f"""
            SELECT
                skill,
                ROUND(AVG(
                    {_salary_case_sql()}
                )) as avg_salary_kzt,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY
                    {_salary_case_sql()}
                )) as median_salary_kzt,
                ROUND(MIN(
                    {_salary_case_sql()}
                )) as min_salary_kzt,
                ROUND(MAX(
                    {_salary_case_sql()}
                )) as max_salary_kzt,
                COUNT(*) as vacancy_count
            FROM vacancies, unnest(skills) as skill
            WHERE (salary_from IS NOT NULL OR salary_to IS NOT NULL)
              AND skill IS NOT NULL AND skill != ''
              {filters_sql}
            GROUP BY skill
            HAVING COUNT(*) >= 5
            ORDER BY median_salary_kzt DESC NULLS LAST
        """)
        result = await db.execute(stmt, params)
        return [
            {
                "skill": row.skill,
                "avg_salary_kzt": int(row.avg_salary_kzt or 0),
                "median_salary_kzt": int(row.median_salary_kzt or 0),
                "min_salary_kzt": int(row.min_salary_kzt or 0),
                "max_salary_kzt": int(row.max_salary_kzt or 0),
                "vacancy_count": row.vacancy_count,
            }
            for row in result
        ]

    return await cache_get_or_set(key, fetch, ANALYTICS_CACHE_TTL)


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
    key = _cache_key("monthly_trends", source=source, region=region, skill=skill, category=category,
                     experience=experience, employment=employment)
    cached = await cache_get(key)
    if cached is not None:
        return cached

    filters_sql, params = _build_vacancy_filters(
        source=source,
        region=region,
        skill=skill,
        category=category,
        experience=experience,
        employment=employment,
        include_deleted=True,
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
    rows = [{"month": row.month, "count": row.count} for row in result]
    await cache_set(key, rows, ANALYTICS_CACHE_TTL)
    return rows


async def get_region_stats(
    db: AsyncSession,
    limit: int = 12,
    source: str | None = None,
    skill: str | None = None,
    category: str | None = None,
    experience: str | None = None,
    employment: str | None = None,
) -> list[dict]:
    key = _cache_key("region_stats_v2", source=source, skill=skill, category=category,
                     experience=experience, employment=employment, limit=limit)
    cached = await cache_get(key)
    if cached is not None:
        return cached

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
            ROUND(AVG({_salary_case_sql()})) as avg_salary_kzt,
            ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY {_salary_case_sql()}))::numeric) as median_salary_kzt
        FROM vacancies
        WHERE 1 = 1
          {filters_sql}
        GROUP BY COALESCE(area_name, 'Не указано')
        ORDER BY vacancy_count DESC, region
        LIMIT :limit
    """)
    result = await db.execute(stmt, {**params, "limit": limit})
    rows = [
        {
            "region": row.region,
            "vacancy_count": row.vacancy_count,
            "with_salary": row.with_salary,
            "without_salary": row.without_salary,
            "avg_salary_kzt": int(row.avg_salary_kzt or 0),
            "median_salary_kzt": int(row.median_salary_kzt or 0),
        }
        for row in result
    ]
    await cache_set(key, rows, ANALYTICS_CACHE_TTL)
    return rows


async def get_experience_distribution(
    db: AsyncSession,
    source: str | None = None,
    region: str | None = None,
    skill: str | None = None,
    category: str | None = None,
    employment: str | None = None,
) -> list[dict]:
    key = _cache_key("experience_dist", source=source, region=region, skill=skill,
                     category=category, employment=employment)
    cached = await cache_get(key)
    if cached is not None:
        return cached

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
    rows = [{"label": experience_label(row.experience), "count": row.count} for row in result]
    await cache_set(key, rows, ANALYTICS_CACHE_TTL)
    return rows


async def get_employment_distribution(
    db: AsyncSession,
    source: str | None = None,
    region: str | None = None,
    skill: str | None = None,
    category: str | None = None,
    experience: str | None = None,
) -> list[dict]:
    key = _cache_key("employment_dist", source=source, region=region, skill=skill,
                     category=category, experience=experience)
    cached = await cache_get(key)
    if cached is not None:
        return cached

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
    rows = [{"label": employment_label(row.employment), "count": row.count} for row in result]
    await cache_set(key, rows, ANALYTICS_CACHE_TTL)
    return rows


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
    key = _cache_key("company_stats", source=source, region=region, skill=skill,
                     category=category, experience=experience, employment=employment, limit=limit)
    cached = await cache_get(key)
    if cached is not None:
        return cached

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
    rows = [
        {
            "company": row.company,
            "vacancy_count": row.vacancy_count,
            "with_salary": row.with_salary,
            "without_salary": row.without_salary,
            "avg_salary_kzt": int(row.avg_salary_kzt or 0),
        }
        for row in result
    ]
    await cache_set(key, rows, ANALYTICS_CACHE_TTL)
    return rows


async def get_summary(db: AsyncSession, source: str | None = None) -> dict:
    key = _cache_key("summary", source=source)
    cached = await cache_get(key)
    if cached is not None:
        return cached

    total_stmt = select(func.count()).select_from(Vacancy).where(Vacancy.deleted_at.is_(None))
    salary_stmt = select(func.count()).select_from(Vacancy).where(
        Vacancy.deleted_at.is_(None),
        (Vacancy.salary_from.isnot(None)) | (Vacancy.salary_to.isnot(None))
    )
    if source and source != "all":
        total_stmt = total_stmt.where(Vacancy.source == source)
        salary_stmt = salary_stmt.where(Vacancy.source == source)

    total = await db.execute(total_stmt)
    with_salary = await db.execute(salary_stmt)
    hh_total = await db.execute(
        select(func.count()).select_from(Vacancy).where(
            Vacancy.source == "hh",
            Vacancy.deleted_at.is_(None),
        )
    )
    tg_total = await db.execute(
        select(func.count()).select_from(Vacancy).where(
            Vacancy.source == "telegram",
            Vacancy.deleted_at.is_(None),
        )
    )
    result = {
        "total_vacancies": total.scalar(),
        "with_salary": with_salary.scalar(),
        "hh_vacancies": hh_total.scalar(),
        "telegram_vacancies": tg_total.scalar(),
    }
    await cache_set(key, result, ANALYTICS_CACHE_TTL)
    return result


async def get_salary_histogram(
    db: AsyncSession,
    source: str | None = None,
    region: str | None = None,
    experience: str | None = None,
    employment: str | None = None,
) -> list[dict]:
    key = _cache_key("salary_histogram", source=source, region=region,
                     experience=experience, employment=employment)
    cached = await cache_get(key)
    if cached is not None:
        return cached

    filters_sql, params = _build_vacancy_filters(
        source=source,
        region=region,
        experience=experience,
        employment=employment,
    )
    stmt = text(f"""
        WITH salaries AS (
            SELECT {_salary_case_sql()} AS salary_kzt
            FROM vacancies
            WHERE (salary_from IS NOT NULL OR salary_to IS NOT NULL)
              {filters_sql}
        )
        SELECT
            bucket,
            COUNT(*) as count
        FROM (
            SELECT
                CASE
                    WHEN salary_kzt < 200000 THEN 'до 200k'
                    WHEN salary_kzt < 400000 THEN '200–400k'
                    WHEN salary_kzt < 600000 THEN '400–600k'
                    WHEN salary_kzt < 800000 THEN '600–800k'
                    WHEN salary_kzt < 1000000 THEN '800k–1M'
                    WHEN salary_kzt < 1500000 THEN '1–1.5M'
                    ELSE '1.5M+'
                END as bucket,
                CASE
                    WHEN salary_kzt < 200000 THEN 1
                    WHEN salary_kzt < 400000 THEN 2
                    WHEN salary_kzt < 600000 THEN 3
                    WHEN salary_kzt < 800000 THEN 4
                    WHEN salary_kzt < 1000000 THEN 5
                    WHEN salary_kzt < 1500000 THEN 6
                    ELSE 7
                END as sort_order
            FROM salaries
            WHERE salary_kzt IS NOT NULL AND salary_kzt > 0
        ) t
        GROUP BY bucket, sort_order
        ORDER BY sort_order
    """)
    result = await db.execute(stmt, params)
    rows = [{"bucket": row.bucket, "count": row.count} for row in result]
    await cache_set(key, rows, ANALYTICS_CACHE_TTL)
    return rows


async def get_skills_compare(
    db: AsyncSession,
    skills: list[str],
    source: str | None = None,
) -> list[dict]:
    key = _cache_key("skills_compare", skills=sorted(skills), source=source)
    cached = await cache_get(key)
    if cached is not None:
        return cached

    skill_counts = await _fetch_skill_counts(db, source=source)
    salary_rows = await _fetch_salary_rows(db, source=source)

    count_map = {r["skill"]: r["count"] for r in skill_counts}
    salary_map = {r["skill"]: r for r in salary_rows}

    trends = []
    for skill in skills:
        trends.append(await get_monthly_trends(db, source=source, skill=skill))

    result = []
    for skill, trend in zip(skills, trends):
        sal = salary_map.get(skill)
        result.append({
            "skill": skill,
            "category": get_skill_category(skill),
            "vacancy_count": count_map.get(skill, 0),
            "avg_salary_kzt": sal["avg_salary_kzt"] if sal else None,
            "median_salary_kzt": sal["median_salary_kzt"] if sal else None,
            "monthly_trend": trend,
        })

    result.sort(key=lambda x: x["vacancy_count"], reverse=True)
    await cache_set(key, result, ANALYTICS_CACHE_TTL)
    return result


async def get_trending_skills(
    db: AsyncSession,
    source: str | None = None,
    limit: int = 15,
) -> list[dict]:
    key = _cache_key("trending_skills", source=source, limit=limit)
    cached = await cache_get(key)
    if cached is not None:
        return cached

    filters_sql, params = _build_vacancy_filters(source=source, include_deleted=True)
    stmt = text(f"""
        WITH counts AS (
            SELECT
                skill,
                COUNT(*) FILTER (
                    WHERE published_at >= NOW() - INTERVAL '3 months'
                ) AS current_count,
                COUNT(*) FILTER (
                    WHERE published_at >= NOW() - INTERVAL '6 months'
                      AND published_at < NOW() - INTERVAL '3 months'
                ) AS previous_count
            FROM vacancies, unnest(skills) AS skill
            WHERE published_at IS NOT NULL
              AND skill IS NOT NULL AND skill != ''
              {filters_sql}
            GROUP BY skill
        )
        SELECT
            skill,
            current_count,
            previous_count,
            current_count - previous_count AS delta
        FROM counts
        WHERE previous_count >= 5 AND current_count >= 5
        ORDER BY
            (current_count - previous_count)::float / NULLIF(previous_count, 0) DESC
        LIMIT :limit
    """)
    result = await db.execute(stmt, {**params, "limit": limit})
    rows = []
    for row in result:
        delta = row.current_count - row.previous_count
        delta_pct = round(delta / row.previous_count * 100, 1) if row.previous_count else 0.0
        rows.append({
            "skill": row.skill,
            "category": get_skill_category(row.skill),
            "current_count": row.current_count,
            "previous_count": row.previous_count,
            "delta": delta,
            "delta_pct": delta_pct,
        })
    await cache_set(key, rows, ANALYTICS_CACHE_TTL)
    return rows


async def get_related_skills(
    db: AsyncSession,
    skill: str,
    source: str | None = None,
    limit: int = 10,
) -> list[dict]:
    key = _cache_key("related_skills", skill=skill, source=source, limit=limit)
    cached = await cache_get(key)
    if cached is not None:
        return cached

    filters_sql, params = _build_vacancy_filters(source=source, skill=skill)
    stmt = text(f"""
        SELECT related_skill AS skill, COUNT(*) AS count
        FROM (
            SELECT related_skill
            FROM vacancies, unnest(skills) AS related_skill
            WHERE skills IS NOT NULL
              AND related_skill IS NOT NULL
              AND related_skill != ''
              AND related_skill != :skill
              {filters_sql}
        ) t
        GROUP BY related_skill
        ORDER BY count DESC, related_skill
        LIMIT :limit
    """)
    result = await db.execute(stmt, {**params, "limit": limit})
    rows = [{"skill": row.skill, "count": row.count} for row in result]
    await cache_set(key, rows, ANALYTICS_CACHE_TTL)
    return rows


async def get_skill_card(
    db: AsyncSession,
    skill: str,
    source: str | None = None,
) -> dict:
    key = _cache_key("skill_card_v2", skill=skill, source=source)
    cached = await cache_get(key)
    if cached is not None:
        return cached

    regions = await get_region_stats(db, limit=5, source=source, skill=skill)
    companies = await get_company_stats(db, limit=5, source=source, skill=skill)
    experience_dist = await get_experience_distribution(db, source=source, skill=skill)
    employment_dist = await get_employment_distribution(db, source=source, skill=skill)
    trend = await get_monthly_trends(db, source=source, skill=skill)
    salary_rows = await _fetch_salary_rows(db, source=source)
    top_skills = await _fetch_skill_counts(db, source=source)
    related_skills = await get_related_skills(db, skill=skill, source=source, limit=10)

    total = next((r["count"] for r in top_skills if r["skill"] == skill), 0)
    salary = next((r for r in salary_rows if r["skill"] == skill), None)

    result = {
        "skill": skill,
        "category": get_skill_category(skill),
        "total_vacancies": total,
        "salary": {
            "avg_salary_kzt": salary["avg_salary_kzt"],
            "median_salary_kzt": salary["median_salary_kzt"],
            "min_salary_kzt": salary["min_salary_kzt"],
            "max_salary_kzt": salary["max_salary_kzt"],
            "vacancy_count": salary["vacancy_count"],
        } if salary else None,
        "top_regions": regions,
        "top_companies": companies,
        "experience_distribution": experience_dist,
        "employment_distribution": employment_dist,
        "monthly_trend": trend,
        "related_skills": related_skills,
    }
    await cache_set(key, result, ANALYTICS_CACHE_TTL)
    return result


async def get_salary_calc(
    db: AsyncSession,
    skill: str,
    source: str | None = None,
    experience: str | None = None,
    region: str | None = None,
) -> dict | None:
    key = _cache_key("salary_calc", skill=skill, source=source, experience=experience, region=region)
    cached = await cache_get(key)
    if cached is not None:
        return cached

    filters_sql, params = _build_vacancy_filters(source=source, experience=experience, region=region, skill=skill)
    salary_sql = _salary_case_sql()

    stmt = text(f"""
        SELECT
            ROUND(AVG(salary_kzt))                                                     AS avg_salary_kzt,
            ROUND(PERCENTILE_CONT(0.5)  WITHIN GROUP (ORDER BY salary_kzt)::numeric)  AS median_salary_kzt,
            ROUND(PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY salary_kzt)::numeric)  AS p25_salary_kzt,
            ROUND(PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY salary_kzt)::numeric)  AS p75_salary_kzt,
            ROUND(MIN(salary_kzt))                                                     AS min_salary_kzt,
            ROUND(MAX(salary_kzt))                                                     AS max_salary_kzt,
            COUNT(*)                                                                   AS sample_count
        FROM (
            SELECT {salary_sql} AS salary_kzt
            FROM vacancies
            WHERE 1 = 1
              {filters_sql}
              AND {salary_sql} IS NOT NULL
        ) t
    """)
    row = (await db.execute(stmt, params)).one()

    if not row.sample_count:
        return None

    companies_stmt = text(f"""
        SELECT
            COALESCE(company, 'Не указано') AS company,
            COUNT(*)                         AS vacancy_count,
            ROUND(AVG({salary_sql}))         AS avg_salary_kzt
        FROM vacancies
        WHERE 1 = 1
          {filters_sql}
          AND {salary_sql} IS NOT NULL
          AND {salary_sql} >= :median
        GROUP BY COALESCE(company, 'Не указано')
        HAVING COUNT(*) >= 2
        ORDER BY avg_salary_kzt DESC
        LIMIT 5
    """)
    companies_rows = await db.execute(companies_stmt, {**params, "median": int(row.median_salary_kzt or 0)})
    top_companies = [
        {"company": r.company, "vacancy_count": r.vacancy_count, "avg_salary_kzt": int(r.avg_salary_kzt or 0)}
        for r in companies_rows
    ]

    result = {
        "skill": skill,
        "experience": experience,
        "region": region,
        "avg_salary_kzt": int(row.avg_salary_kzt or 0),
        "median_salary_kzt": int(row.median_salary_kzt or 0),
        "p25_salary_kzt": int(row.p25_salary_kzt or 0),
        "p75_salary_kzt": int(row.p75_salary_kzt or 0),
        "min_salary_kzt": int(row.min_salary_kzt or 0),
        "max_salary_kzt": int(row.max_salary_kzt or 0),
        "sample_count": int(row.sample_count),
        "top_companies": top_companies,
    }
    await cache_set(key, result, ANALYTICS_CACHE_TTL)
    return result


async def get_skill_gap(
    db: AsyncSession,
    user_skills: list[str],
    source: str | None = None,
) -> dict:
    key = _cache_key("skill_gap", skills=sorted(user_skills), source=source)
    cached = await cache_get(key)
    if cached is not None:
        return cached

    filters_sql, params = _build_vacancy_filters(source=source)

    # normalize user_skills to canonical casing stored in DB
    user_skills_lower = [s.lower() for s in user_skills]
    norm_stmt = text("""
        SELECT DISTINCT s FROM (SELECT unnest(skills) AS s FROM vacancies) t
        WHERE lower(s) = ANY(:skills_lower)
    """)
    norm_rows = (await db.execute(norm_stmt, {"skills_lower": user_skills_lower})).fetchall()
    canonical_skills = [r[0] for r in norm_rows] if norm_rows else user_skills

    total_stmt = text(f"SELECT COUNT(*) FROM vacancies WHERE 1=1 {filters_sql}")
    total = int((await db.execute(total_stmt, params)).scalar() or 0)

    if not total:
        return {"total_vacancies": 0, "matched_vacancies": 0, "match_pct": 0.0, "missing_skills": []}

    _arr_param = bindparam("user_skills", type_=ARRAY(String))
    matched_stmt = text(f"""
        SELECT COUNT(*) FROM vacancies
        WHERE 1=1 {filters_sql}
          AND skills && :user_skills
    """).bindparams(_arr_param)
    matched = int((await db.execute(matched_stmt, {**params, "user_skills": canonical_skills})).scalar() or 0)

    _arr_param2 = bindparam("user_skills", type_=ARRAY(String))
    missing_stmt = text(f"""
        SELECT skill, COUNT(*) AS cnt
        FROM vacancies, unnest(skills) AS skill
        WHERE 1=1 {filters_sql}
          AND skills && :user_skills
          AND NOT (:user_skills @> ARRAY[skill]::varchar[])
          AND skill IS NOT NULL AND skill != ''
        GROUP BY skill
        ORDER BY cnt DESC
        LIMIT 10
    """).bindparams(_arr_param2)
    missing_rows = list((await db.execute(missing_stmt, {**params, "user_skills": canonical_skills})))

    candidate_skills = [r.skill for r in missing_rows]

    # batch: extra vacancies for each candidate
    extra_tasks = []
    for skill in candidate_skills:
        _arr_p_new = bindparam("new_skill", type_=ARRAY(String))
        _arr_p_usr = bindparam("user_skills", type_=ARRAY(String))
        extra_stmt = text(f"""
            SELECT COUNT(*) FROM vacancies
            WHERE 1=1 {filters_sql}
              AND skills && :new_skill
              AND NOT (skills && :user_skills)
        """).bindparams(_arr_p_new, _arr_p_usr)
        extra_tasks.append(db.execute(extra_stmt, {**params, "new_skill": [skill], "user_skills": canonical_skills}))

    salary_sql = _salary_case_sql()
    skills_lower = [s.lower() for s in candidate_skills]
    sal_stmt = text(f"""
        SELECT lower(s) AS skill_lower, ROUND(AVG({salary_sql})) AS avg_sal
        FROM vacancies, unnest(skills) AS s
        WHERE 1=1 {filters_sql}
          AND lower(s) = ANY(:skills_lower)
          AND {salary_sql} IS NOT NULL
        GROUP BY lower(s)
    """)
    extra_results, sal_result = await asyncio.gather(
        asyncio.gather(*extra_tasks),
        db.execute(sal_stmt, {**params, "skills_lower": skills_lower}),
    )
    sal_map = {row.skill_lower: int(row.avg_sal) for row in sal_result if row.avg_sal}

    missing_skills = []
    for r, extra_res in zip(missing_rows, extra_results):
        extra = int(extra_res.scalar() or 0)
        avg_sal = sal_map.get(r.skill.lower())
        priority = extra * (avg_sal or 0) // 1_000_000
        missing_skills.append({
            "skill": r.skill,
            "co_occurrence": int(r.cnt),
            "extra_vacancies": extra,
            "avg_salary_kzt": avg_sal,
            "priority_score": priority,
        })

    missing_skills.sort(key=lambda x: x["priority_score"], reverse=True)

    result = {
        "total_vacancies": total,
        "matched_vacancies": matched,
        "match_pct": round(matched / total * 100, 1) if total else 0.0,
        "missing_skills": missing_skills,
    }
    await cache_set(key, result, ANALYTICS_CACHE_TTL)
    return result
