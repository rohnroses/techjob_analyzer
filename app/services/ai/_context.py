import logging

from app.core.cache import cache_get, cache_set
from app.services.analytics import (
    get_company_stats,
    get_employment_distribution,
    get_experience_distribution,
    get_monthly_trends,
    get_region_stats,
    get_salary_by_skill,
    get_skill_breakdown,
    get_skills_compare,
    get_summary,
    get_top_skills,
)
from app.services.skill_taxonomy import SKILL_CATEGORY_LABELS
from app.services.value_labels import EMPLOYMENT_LABELS, EXPERIENCE_LABELS

from ._client import SHORT_LIST_LIMIT, SKILL_FETCH_LIMIT
from ._nlp import (
    _detect_category,
    _detect_employment,
    _detect_experience,
    _detect_mentioned_skills,
    _detect_region,
    _detect_regions,
    _is_hype_question,
)
from ._utils import _fmt_salary, _source_description

logger = logging.getLogger(__name__)


async def build_context(db, source: str = "all") -> str:
    cache_key = f"ai_context:{source}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return cached

    top_skills = await get_top_skills(db, limit=20, source=source)
    grouped_skills = await get_skill_breakdown(db, limit_per_category=6, source=source)
    salaries = await get_salary_by_skill(db, limit=15, source=source)
    trends = await get_monthly_trends(db, source=source)
    summary = await get_summary(db, source=source)
    regions = await get_region_stats(db, limit=8, source=source)
    experience_rows = await get_experience_distribution(db, source=source)
    employment_rows = await get_employment_distribution(db, source=source)
    companies = await get_company_stats(db, limit=8, source=source)

    skills_str = ", ".join(f"{s['skill']} ({s['count']})" for s in top_skills)
    grouped_str = "\n".join(
        f"  - {group['label']}: " + ", ".join(f"{item['skill']} ({item['count']})" for item in group["items"])
        for group in grouped_skills
    )
    salary_str = "\n".join(
        f"  - {s['skill']}: {_fmt_salary(s['avg_salary_kzt'])} (вакансий: {s['vacancy_count']})"
        for s in salaries
    )
    trends_str = ", ".join(f"{t['month']}: {t['count']}" for t in trends[-6:])
    region_str = ", ".join(f"{row['region']} ({row['vacancy_count']})" for row in regions)
    experience_str = ", ".join(f"{row['label']} ({row['count']})" for row in experience_rows)
    employment_str = ", ".join(f"{row['label']} ({row['count']})" for row in employment_rows)
    company_str = ", ".join(f"{row['company']} ({row['vacancy_count']})" for row in companies)

    context = f"""Данные IT-рынка Казахстана по источнику: {_source_description(source)}.

Всего вакансий: {summary['total_vacancies']} | С указанной зарплатой: {summary['with_salary']}
Вакансии без зарплаты означают, что зарплата не указана в объявлении. Это не нулевая зарплата и не признак низкой оплаты само по себе.

Топ востребованных навыков: {skills_str}

Разбивка навыков по категориям:
{grouped_str}

Средние зарплаты по навыкам (KZT/мес):
{salary_str}

Топ регионов: {region_str}

Распределение по опыту: {experience_str}

Распределение по занятости: {employment_str}

Топ работодателей: {company_str}

Динамика вакансий (последние 6 месяцев): {trends_str}"""

    await cache_set(cache_key, context, 600)
    return context


async def build_question_specific_context(question: str, db, source: str = "all") -> str:
    mentioned = _detect_mentioned_skills(question)
    category = _detect_category(question)
    region = await _detect_region(question, db, source)
    regions = await _detect_regions(question, db, source)
    experience = _detect_experience(question)
    employment = _detect_employment(question)
    q = question.lower()
    is_hype = _is_hype_question(question)
    wants_company = any(word in q for word in ["компан", "работодател", "employer", "company"])
    wants_region = any(word in q for word in ["регион", "город", "region", "city", "где"])
    wants_salary = any(word in q for word in ["зарплат", "salary", "оклад", "плат", "доход"])
    single_skill = mentioned[0] if len(mentioned) == 1 else None

    if not any([mentioned, category, region, experience, employment, wants_company, wants_region, is_hype]):
        return ""

    skill_rows = await get_top_skills(db, limit=SKILL_FETCH_LIMIT, source=source, region=region, experience=experience, employment=employment)
    salary_rows = await get_salary_by_skill(db, limit=SKILL_FETCH_LIMIT, source=source, region=region, experience=experience, employment=employment)
    skill_map = {row["skill"]: row["count"] for row in skill_rows}
    salary_map = {
        row["skill"]: {
            "avg_salary_kzt": row["avg_salary_kzt"],
            "median_salary_kzt": row["median_salary_kzt"],
            "vacancy_count": row["vacancy_count"],
        }
        for row in salary_rows
    }

    lines: list[str] = []
    if region:
        lines.append(f"Регион вопроса: {region}")
    if experience:
        lines.append(f"Фильтр по опыту: {EXPERIENCE_LABELS.get(experience, experience)}")
    if employment:
        lines.append(f"Фильтр по занятости: {EMPLOYMENT_LABELS.get(employment, employment)}")
    if category:
        lines.append(f"Фильтр по категории: {SKILL_CATEGORY_LABELS[category]}")

    for skill in mentioned:
        demand = skill_map.get(skill)
        salary = salary_map.get(skill)
        if demand is None and salary is None:
            continue
        parts = [skill]
        if demand is not None:
            parts.append(f"спрос: {demand}")
        if salary is not None:
            parts.append(
                "зарплата: "
                f"средняя {_fmt_salary(salary['avg_salary_kzt'])}, "
                f"медиана {_fmt_salary(salary['median_salary_kzt'])} "
                f"(выборка: {salary['vacancy_count']})"
            )
        lines.append("  - " + "; ".join(parts))

    if len(mentioned) >= 2:
        compare_rows = await get_skills_compare(db, mentioned, source=source)
        lines.append("Сравнение выбранных навыков:")
        for row in compare_rows:
            trend_tail = ", ".join(f"{point['month']} ({point['count']})" for point in row["monthly_trend"][-3:])
            lines.append(
                "  - "
                f"{row['skill']}: спрос {row['vacancy_count']}, "
                f"средняя зарплата {row['avg_salary_kzt'] or 'нет данных'}, "
                f"медиана {row['median_salary_kzt'] or 'нет данных'}, "
                f"последние месяцы {trend_tail or 'нет данных'}"
            )

    if len(regions) >= 2:
        region_compare_rows = await get_region_stats(
            db,
            limit=50,
            source=source,
            skill=single_skill,
            category=category,
            experience=experience,
            employment=employment,
        )
        region_map = {row["region"]: row for row in region_compare_rows}
        selected_regions = [region_map[item] for item in regions if item in region_map]
        if selected_regions:
            if wants_salary:
                lines.append("Сравнение регионов по зарплатам:")
                for row in selected_regions:
                    lines.append(
                        "  - "
                        f"{row['region']}: средняя {row['avg_salary_kzt'] or 'нет данных'} KZT, "
                        f"медиана {row['median_salary_kzt'] or 'нет данных'} KZT, "
                        f"зарплата указана в {row['with_salary']} из {row['vacancy_count']} вакансий. "
                        "Вакансии без зарплаты означают, что зарплата не указана, а не что она нулевая."
                    )
            else:
                lines.append("Сравнение регионов по спросу:")
                for row in selected_regions:
                    lines.append(
                        "  - "
                        f"{row['region']}: вакансий {row['vacancy_count']}, "
                        f"с зарплатой {row['with_salary']}, без зарплаты {row['without_salary']}."
                    )

    if is_hype:
        hype_skills = [skill for skill in ["Machine Learning", "Data Science", "Data Engineering", "Data Analytics"] if skill_map.get(skill) or salary_map.get(skill)]
        if hype_skills:
            hype_compare = await get_skills_compare(db, hype_skills, source=source)
            ai_ml_total = sum(row["vacancy_count"] for row in hype_compare)
            lines.append("Сигналы по AI/ML и data-направлению:")
            lines.append(
                f"  - В выбранном AI/ML и data-сегменте {ai_ml_total} упоминаний навыков "
                f"из {sum(row['count'] for row in skill_rows)} всех упоминаний навыков в этом срезе."
            )
            for row in hype_compare:
                trend_tail = ", ".join(f"{point['month']} ({point['count']})" for point in row["monthly_trend"][-4:])
                lines.append(
                    "  - "
                    f"{row['skill']}: спрос {row['vacancy_count']}, "
                    f"средняя зарплата {row['avg_salary_kzt'] or 'нет данных'}, "
                    f"медиана {row['median_salary_kzt'] or 'нет данных'}, "
                    f"тренд {trend_tail or 'нет данных'}"
                )
            lines.append(
                "  - Для вопроса про пузырь или перегрев делай осторожный вывод: "
                "по этой выборке можно говорить только о признаках хайпа или устойчивого роста, а не доказывать наличие пузыря."
            )

    import asyncio
    (
        filtered_skill_rows,
        filtered_salary_rows,
        filtered_regions,
        filtered_experience,
        filtered_employment,
        filtered_companies,
        filtered_trends,
    ) = await asyncio.gather(
        get_top_skills(db, limit=8, source=source, category=category, region=region, experience=experience, employment=employment),
        get_salary_by_skill(db, limit=8, source=source, category=category, region=region, experience=experience, employment=employment),
        get_region_stats(db, limit=SHORT_LIST_LIMIT, source=source, skill=single_skill, category=category, experience=experience, employment=employment),
        get_experience_distribution(db, source=source, region=region, skill=single_skill, category=category, employment=employment),
        get_employment_distribution(db, source=source, region=region, skill=single_skill, category=category, experience=experience),
        get_company_stats(db, limit=SHORT_LIST_LIMIT, source=source, region=region, skill=single_skill, category=category, experience=experience, employment=employment),
        get_monthly_trends(db, source=source, region=region, skill=single_skill, category=category, experience=experience, employment=employment),
    )

    if filtered_skill_rows:
        lines.append(
            "Топ навыков в этом срезе: "
            + ", ".join(f"{row['skill']} ({row['count']})" for row in filtered_skill_rows[:5])
        )
    if filtered_salary_rows:
        lines.append(
            "Лидеры по зарплатам в этом срезе: "
            + ", ".join(f"{row['skill']} ({_fmt_salary(row['avg_salary_kzt'])})" for row in filtered_salary_rows[:5])
        )
    if filtered_regions:
        lines.append(
            "Топ регионов для этого среза: "
            + ", ".join(f"{row['region']} ({row['vacancy_count']})" for row in filtered_regions[:5])
        )
    if filtered_experience:
        lines.append(
            "Распределение по опыту: "
            + ", ".join(f"{row['label']} ({row['count']})" for row in filtered_experience[:4])
        )
    if filtered_employment:
        lines.append(
            "Распределение по занятости: "
            + ", ".join(f"{row['label']} ({row['count']})" for row in filtered_employment[:4])
        )
    if filtered_companies:
        lines.append(
            "Топ компаний в этом срезе: "
            + ", ".join(f"{row['company']} ({row['vacancy_count']})" for row in filtered_companies[:5])
        )
    if filtered_trends:
        lines.append(
            "Тренд в этом срезе: "
            + ", ".join(f"{row['month']} ({row['count']})" for row in filtered_trends[-4:])
        )

    if not lines:
        return ""
    return "Фокусный срез по вопросу:\n" + "\n".join(lines)
