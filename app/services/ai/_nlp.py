import re

from app.services.analytics import get_region_stats
from app.services.skill_taxonomy import CATEGORY_ORDER, SKILL_CATEGORY_LABELS

from ._client import CATEGORY_HINTS, CYRILLIC_SKILL_ALIASES, EMPLOYMENT_KEYWORDS, EXPERIENCE_KEYWORDS, REGION_ALIASES, TRACKED_SKILLS


def _detect_mentioned_skills(question: str) -> list[str]:
    q = question.lower()
    found: list[str] = []
    for skill in TRACKED_SKILLS:
        token = re.escape(skill.lower())
        pattern = rf"(?<![a-zа-я0-9]){token}(?![a-zа-я0-9])"
        if re.search(pattern, q):
            found.append(skill)
            continue
        for alias in CYRILLIC_SKILL_ALIASES.get(skill, []):
            alias_token = re.escape(alias.lower())
            if re.search(rf"(?<![a-zа-я0-9]){alias_token}(?![a-zа-я0-9])", q):
                found.append(skill)
                break
    return found


def _detect_category(question: str) -> str | None:
    q = question.lower()
    for category in CATEGORY_ORDER:
        if category in q:
            return category
        if any(hint in q for hint in CATEGORY_HINTS.get(category, [])):
            return category
        label = SKILL_CATEGORY_LABELS[category].lower()
        if label in q:
            return category
    return None


def _detect_experience(question: str) -> str | None:
    q = question.lower()
    for value, keywords in EXPERIENCE_KEYWORDS.items():
        if any(keyword in q for keyword in keywords):
            return value
    return None


def _detect_employment(question: str) -> str | None:
    q = question.lower()
    for value, keywords in EMPLOYMENT_KEYWORDS.items():
        if any(keyword in q for keyword in keywords):
            return value
    return None


def _detect_source_mentions(question: str) -> list[str]:
    q = question.lower()
    found: list[str] = []
    if "hh" in q:
        found.append("hh")
    if "telegram" in q or "тг" in q:
        found.append("telegram")
    return found


def _is_hype_question(question: str) -> bool:
    q = question.lower()
    return any(word in q for word in ["пузыр", "hype", "bubble", "overheat"]) or (
        "перегрет" in q and any(word in q for word in ["ai", "ml", "machine learning", "data science"])
    )


def _is_source_ambiguity_question(question: str) -> bool:
    q = question.lower()
    return (
        ("hh" in q and ("telegram" in q or "тг" in q))
        or ("telegram" in q and any(word in q for word in ["раньше", "сигнал", "слабее", "искажа", "отлич"]))
    )


def _is_speculative_question(question: str) -> bool:
    q = question.lower()
    return any(
        word in q
        for word in ["номер 1 через", "через 6 месяцев", "стоит ли вообще учить", "хорошая ставка", "скоро исчезнут"]
    )


def _is_related_question(question: str) -> bool:
    q = question.lower()
    mentioned = _detect_mentioned_skills(question)
    return len(mentioned) == 1 and any(
        word in q
        for word in ["связан", "рядом", "вместе", "идут рядом", "соседств", "co-occur", "related", "добавить", "усилить", "улучшить", "прокачать", "учить рядом"]
    )


def _detect_chart_type(question: str) -> str:
    q = question.lower()
    mentioned = _detect_mentioned_skills(question)
    wants_skill_chart = any(w in q for w in ["скилл", "скиллы", "навык", "навыки", "skill", "skills", "стек", "стеки"])
    wants_region_chart = any(w in q for w in ["регион", "регионы", "город", "города", "городам", "region", "regions", "city", "cities"])
    wants_experience_chart = any(w in q for w in ["опыт", "уровень", "грейд", "стаж"])
    wants_employment_chart = any(w in q for w in ["занятост", "формат работы", "тип занятости", "employment"])
    wants_salary_chart = any(w in q for w in ["зарплат", "salary", "платит", "оклад", "доход", "деньг"])
    wants_trend_chart = any(w in q for w in ["тренд", "trend", "месяц", "динамик", "рост", "раст", "менял", "изменени", "за год", "за последний год", "по месяцам"])
    wants_compare = len(mentioned) >= 2 and (
        any(w in q for w in ["сравн", "compare", "vs", "или", "между"])
        or " и " in q
    )
    wants_histogram = wants_salary_chart and any(w in q for w in ["диапазон", "диапазонах", "гистограмм", "histogram", "распредел"])
    wants_related = len(mentioned) == 1 and any(
        w in q for w in ["связан", "рядом", "вместе", "идут рядом", "related", "co-occur", "сочета", "соседств"]
    )
    wants_recommendation = len(mentioned) == 1 and any(
        w in q for w in ["добавить", "усилить", "улучшить", "прокачать", "стоит добавить", "учить рядом"]
    )
    wants_growth_leaders = any(w in q for w in ["сильнее всего раст", "сильнее раст", "быстрее всего раст", "вырос", "лидируют по росту"]) and not mentioned
    wants_source_compare = "hh" in q and "telegram" in q
    wants_salary_threshold = "от 800" in q or "800k" in q or "800 k" in q
    wants_broad_path_choice = "frontend" in q and "backend" in q and "data" in q
    wants_decline_or_future = any(w in q for w in ["стагниру", "пада", "исчез", "номер 1 через", "через 6 месяцев"])
    wants_single_skill_overheat = "перегрет" in q and len(mentioned) == 1
    wants_undervalued = "недооцен" in q
    regions_mentioned = sum(
        1
        for aliases in REGION_ALIASES.values()
        if any(alias in q for alias in aliases)
    )
    wants_region_compare = regions_mentioned >= 2

    if wants_histogram:
        return "salary_histogram"
    if wants_source_compare:
        return "generic_bar"
    if wants_undervalued:
        return "generic_bar"
    if wants_salary_threshold:
        return "generic_bar"
    if wants_broad_path_choice:
        return "generic_bar"
    if wants_single_skill_overheat:
        return "generic_bar"
    if wants_region_chart and ("без зарплат" in q or "без зарплаты" in q):
        return "regions"
    if wants_region_compare:
        return "generic_bar"
    if wants_growth_leaders:
        return "generic_bar"
    if wants_decline_or_future:
        return "generic_bar"
    if wants_recommendation:
        return "related_skills"
    if wants_related:
        return "related_skills"
    if wants_compare:
        return "skill_compare"
    if wants_salary_chart:
        return "salaries"
    if any(w in q for w in ["компан", "работодател", "employer", "company"]):
        return "companies"
    if wants_region_chart or any(w in q for w in ["где больше", "по городам"]):
        return "regions"
    if wants_experience_chart:
        return "experience"
    if wants_employment_chart:
        return "employment"
    if wants_trend_chart:
        return "trends"
    if wants_skill_chart:
        return "skills"
    return "skills"


def _detect_answer_mode(question: str) -> str:
    q = question.lower()
    if _is_hype_question(question):
        return "hype"
    if _is_related_question(question):
        return "related"
    if _is_source_ambiguity_question(question):
        return "source"
    if _is_speculative_question(question):
        return "speculative"
    if any(word in q for word in ["сравн", "compare", "vs", "или"]):
        return "comparison"
    if any(word in q for word in ["компан", "работодател", "employer", "company"]):
        return "company"
    if any(word in q for word in ["зарплат", "salary", "оклад", "плат"]):
        return "salary"
    if any(word in q for word in ["тренд", "динам", "рост", "снижен", "измен"]):
        return "trend"
    if any(word in q for word in ["занятост", "формат работы", "тип занятости", "employment"]):
        return "employment"
    if any(word in q for word in ["опыт", "уровень", "грейд", "стаж"]):
        return "experience"
    if any(word in q for word in ["регион", "город", "region", "city", "где", "алматы", "астана"]):
        return "region"
    if any(word in q for word in ["категор", "стек", "stack", "framework", "фреймворк", "язык", "роль"]):
        return "category"
    return "demand"


async def _detect_region(question: str, db, source: str = "all") -> str | None:
    q = question.lower()
    regions = await get_region_stats(db, limit=20, source=source)
    for row in regions:
        region = row["region"]
        if not region:
            continue
        region_lower = region.lower()
        aliases = REGION_ALIASES.get(region, [region_lower])
        if region_lower in q or any(alias in q for alias in aliases):
            return region
    return None


async def _detect_regions(question: str, db, source: str = "all") -> list[str]:
    q = question.lower()
    regions = await get_region_stats(db, limit=30, source=source)
    found: list[str] = []
    for row in regions:
        region = row["region"]
        if not region:
            continue
        region_lower = region.lower()
        aliases = REGION_ALIASES.get(region, [region_lower])
        if region_lower in q or any(alias in q for alias in aliases):
            found.append(region)
    return found
