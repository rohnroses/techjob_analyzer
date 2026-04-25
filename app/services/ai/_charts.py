from app.services.analytics import (
    get_company_stats,
    get_employment_distribution,
    get_experience_distribution,
    get_monthly_trends,
    get_region_stats,
    get_salary_by_skill,
    get_salary_histogram,
    get_skill_card,
    get_skills_compare,
    get_top_skills,
    get_trending_skills,
)
from app.services.skill_taxonomy import get_category_skills

from ._client import SALARY_TOP_LIMIT, SALARY_THRESHOLD_KZT, SKILL_FETCH_LIMIT, SKILL_FETCH_LIMIT_LARGE
from ._nlp import (
    _detect_category,
    _detect_chart_type,
    _detect_employment,
    _detect_experience,
    _detect_mentioned_skills,
    _detect_region,
    _detect_regions,
    _detect_source_mentions,
    _is_hype_question,
)
from ._utils import _filter_rows_by_mentioned_skills, _top_skills_in_high_salary_vacancies


async def _build_generic_bar_chart(question: str, db, source: str) -> dict | None:
    q = question.lower()
    mentioned = _detect_mentioned_skills(question)
    category = _detect_category(question)
    regions = await _detect_regions(question, db, source)
    sources = _detect_source_mentions(question)

    if "недооцен" in q:
        skill_rows = await get_top_skills(db, limit=SKILL_FETCH_LIMIT_LARGE, source=source)
        salary_rows = await get_salary_by_skill(db, limit=100, source=source)
        count_map = {row["skill"]: row["count"] for row in skill_rows}
        candidates = []
        for row in salary_rows:
            demand = count_map.get(row["skill"], 0)
            if demand <= 0:
                continue
            score = row["median_salary_kzt"] / max(demand, 1)
            candidates.append({"label": row["skill"], "value": int(score)})
        candidates.sort(key=lambda row: row["value"], reverse=True)
        return {"type": "generic_bar", "data": candidates[:8]}

    if "от 800" in q or "800k" in q or "800 k" in q:
        rows = await _top_skills_in_high_salary_vacancies(db, source=source, threshold_kzt=SALARY_THRESHOLD_KZT, limit=8)
        if rows:
            return {"type": "generic_bar", "data": rows}

    if "frontend" in q and "backend" in q and "data" in q:
        backend_rows = await get_top_skills(db, limit=SKILL_FETCH_LIMIT, source=source, category="specializations")
        data_rows = await get_top_skills(db, limit=SKILL_FETCH_LIMIT, source=source, category="data")
        bars = [
            {"label": "Frontend", "value": next((row["count"] for row in backend_rows if row["skill"] == "Frontend"), 0)},
            {"label": "Backend", "value": next((row["count"] for row in backend_rows if row["skill"] == "Backend"), 0)},
            {"label": "Data", "value": sum(row["count"] for row in data_rows)},
        ]
        return {"type": "generic_bar", "data": bars}

    if "hh" in sources and "telegram" in sources:
        bars: list[dict] = []
        skill = mentioned[0] if len(mentioned) == 1 else None
        for item_source, label in [("hh", "HH"), ("telegram", "Telegram")]:
            if skill:
                rows = await get_top_skills(db, limit=SKILL_FETCH_LIMIT_LARGE, source=item_source)
                value = next((row["count"] for row in rows if row["skill"] == skill), 0)
            elif category:
                rows = await get_top_skills(db, limit=SKILL_FETCH_LIMIT_LARGE, source=item_source, category=category)
                value = sum(row["count"] for row in rows)
            else:
                from app.services.analytics import get_summary
                summary = await get_summary(db, source=item_source)
                value = int(summary["total_vacancies"])
            bars.append({"label": label, "value": value})
        return {"type": "generic_bar", "data": bars}

    if len(regions) >= 2:
        if any(w in q for w in ["зарплат", "salary", "оклад", "плат"]):
            bars = []
            region_rows = await get_region_stats(db, limit=50, source=source, skill=mentioned[0] if len(mentioned) == 1 else None, category=category)
            region_map = {row["region"]: row for row in region_rows}
            for region in regions:
                row = region_map.get(region)
                if row:
                    bars.append({"label": region, "value": int(row["avg_salary_kzt"] or 0)})
            if bars:
                return {"type": "generic_bar", "data": bars}

        bars = []
        region_rows = await get_region_stats(db, limit=50, source=source, skill=mentioned[0] if len(mentioned) == 1 else None, category=category)
        region_map = {row["region"]: row for row in region_rows}
        for region in regions:
            row = region_map.get(region)
            if row:
                value = int(row["without_salary"] if "без зарплат" in q or "без зарплаты" in q else row["vacancy_count"])
                bars.append({"label": region, "value": value})
        if bars:
            return {"type": "generic_bar", "data": bars}

    if "перегрет" in q and len(mentioned) == 1:
        trend = await get_monthly_trends(db, source=source, skill=mentioned[0])
        if trend:
            return {"type": "trends", "data": trend}

    if any(w in q for w in ["сильнее всего раст", "быстрее всего раст", "вырос", "лидируют по росту", "сигналы"]) and not mentioned:
        if category:
            category_skills = get_category_skills(category)[:12]
            if category_skills:
                compare_rows = await get_skills_compare(db, category_skills, source=source)
                rows = []
                for row in compare_rows:
                    trend = row["monthly_trend"]
                    current = trend[-1]["count"] if trend else 0
                    previous = trend[-2]["count"] if len(trend) > 1 else 0
                    rows.append({"label": row["skill"], "value": current - previous})
                rows = [row for row in rows if row["value"] > 0]
                rows.sort(key=lambda row: row["value"], reverse=True)
                if rows:
                    return {"type": "generic_bar", "data": rows[:8]}

        rows = await get_trending_skills(db, source=source, limit=10)
        if category:
            rows = [row for row in rows if row["category"] == category]
        if rows:
            return {
                "type": "generic_bar",
                "data": [{"label": row["skill"], "value": row["delta"]} for row in rows[:8]],
            }

    if len(mentioned) == 1 and any(w in q for w in ["добавить", "усилить", "улучшить", "прокачать", "учить рядом"]):
        card = await get_skill_card(db, mentioned[0], source=source)
        return {
            "type": "generic_bar",
            "data": [{"label": row["skill"], "value": row["count"]} for row in card["related_skills"][:6]],
        }

    if "номер 1" in q or "через 6 месяцев" in q:
        rows = await get_trending_skills(db, source=source, limit=8)
        if rows:
            return {
                "type": "generic_bar",
                "data": [{"label": row["skill"], "value": row["delta"]} for row in rows[:5]],
            }

    if any(w in q for w in ["стагниру", "пада", "исчез"]):
        tracked_skills = ["React", "Vue", "Angular", "Java", "Go", "PHP", "1C", "Kotlin", "Swift", "Node.js", "Django", "FastAPI"]
        compare_rows = await get_skills_compare(db, tracked_skills, source=source)
        rows = []
        for row in compare_rows:
            trend = row["monthly_trend"]
            current = trend[-1]["count"] if trend else 0
            previous = trend[-2]["count"] if len(trend) > 1 else 0
            rows.append({"label": row["skill"], "value": current - previous})
        rows.sort(key=lambda row: row["value"])
        return {"type": "generic_bar", "data": rows[:5]}

    return None


async def build_chart_data(question: str, db, source: str = "all") -> dict:
    chart_type = _detect_chart_type(question)
    category = _detect_category(question)
    region = await _detect_region(question, db, source)
    experience = _detect_experience(question)
    employment = _detect_employment(question)
    mentioned = _detect_mentioned_skills(question)
    single_skill = mentioned[0] if len(mentioned) == 1 else None

    if _is_hype_question(question):
        hype_skills = ["Machine Learning", "Data Science", "Data Engineering", "Data Analytics"]
        data = await get_skills_compare(db, hype_skills, source=source)
        data = [row for row in data if row["vacancy_count"] > 0]
        if data:
            return {"type": "skill_compare", "data": data}

    if chart_type == "generic_bar":
        generic_chart = await _build_generic_bar_chart(question, db, source)
        if generic_chart is not None:
            return generic_chart

    if chart_type == "salary_histogram":
        data = await get_salary_histogram(db, source=source, region=region, experience=experience, employment=employment)
        return {"type": "salary_histogram", "data": data}

    if chart_type == "related_skills" and single_skill:
        card = await get_skill_card(db, single_skill, source=source)
        return {"type": "skills", "data": card["related_skills"]}

    if chart_type == "skill_compare" and len(mentioned) >= 2:
        data = await get_skills_compare(db, mentioned[:8], source=source)
        return {"type": "skill_compare", "data": data}

    if chart_type == "salaries":
        data = await get_salary_by_skill(db, limit=SALARY_TOP_LIMIT, source=source, category=category, region=region, experience=experience, employment=employment)
        data = _filter_rows_by_mentioned_skills(data, mentioned) or data
        return {"type": "salaries", "data": data}

    if chart_type == "trends":
        data = await get_monthly_trends(db, source=source, region=region, skill=single_skill, category=category, experience=experience, employment=employment)
        return {"type": "trends", "data": data}

    if chart_type == "regions":
        data = await get_region_stats(db, limit=12, source=source, skill=single_skill, category=category, experience=experience, employment=employment)
        return {"type": "regions", "data": data}

    if chart_type == "experience":
        data = await get_experience_distribution(db, source=source, region=region, skill=single_skill, category=category, employment=employment)
        return {"type": "experience", "data": data}

    if chart_type == "employment":
        data = await get_employment_distribution(db, source=source, region=region, skill=single_skill, category=category, experience=experience)
        return {"type": "employment", "data": data}

    if chart_type == "companies":
        data = await get_company_stats(db, limit=12, source=source, region=region, skill=single_skill, category=category, experience=experience, employment=employment)
        return {"type": "companies", "data": data}

    data = await get_top_skills(db, limit=20, source=source, category=category, region=region, experience=experience, employment=employment)
    data = _filter_rows_by_mentioned_skills(data, mentioned) or data
    return {"type": "skills", "data": data}
