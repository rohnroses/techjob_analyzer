import json
from typing import AsyncIterator

from groq import AsyncGroq

from app.core.config import settings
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
from app.services.skill_taxonomy import CATEGORY_ORDER, SKILL_CATEGORY_LABELS
from app.services.value_labels import EMPLOYMENT_LABELS, EXPERIENCE_LABELS

client = AsyncGroq(api_key=settings.GROQ_API_KEY)

SYSTEM_PROMPT = """Ты — аналитик IT-рынка труда Казахстана. У тебя есть данные из собранной выборки вакансий hh.kz, Telegram-каналов или их комбинации, а не полный индекс рынка.
Отвечай только на основе предоставленных данных. Будь конкретным — называй цифры.
Не выдавай показатели выборки за полный объём рынка. Если пользователь спрашивает так, будто это весь рынок, аккуратно уточни, что вывод сделан по собранной выборке.
Если вопрос узкий, сначала отвечай по ближайшей релевантной категории или навыку из контекста.
Не повторяй один и тот же шаблон ответа. Меняй структуру в зависимости от вопроса:
- для спроса: дай лидеров, короткий вывод и практическую интерпретацию;
- для зарплат: назови лидеров, разницу между ними и оговори размер выборки;
- для трендов: опиши направление динамики и самый заметный сдвиг;
- для сравнения: сравни по нескольким метрикам и сделай вывод;
- для категорий: явно разделяй языки, фреймворки, данные, инфраструктуру и специализации.
Если данных мало, прямо скажи, что выборка маленькая, но всё равно дай лучший доступный вывод.
Если в вопросе есть регион, уровень опыта, формат занятости или компания, используй именно этот срез, а не общий рынок.
Отвечай на языке пользователя (русский или английский)."""

CATEGORY_HINTS = {
    "languages": ["язык", "языки", "language", "languages"],
    "frameworks": ["фреймворк", "framework", "frameworks", "fastapi", "django", "react", "vue", "angular", "node.js", "next.js"],
    "data": ["data", "данн", "ml", "machine learning", "analytics", "analytics", "bi", "sql", "postgres", "redis", "kafka"],
    "infrastructure": ["infra", "инфра", "devops tools", "docker", "kubernetes", "aws", "terraform", "linux"],
    "specializations": ["роль", "roles", "specialization", "specializations", "backend", "frontend", "fullstack", "qa", "devops", "android", "ios"],
}

TRACKED_SKILLS = [
    "Python", "JavaScript", "TypeScript", "Java", "Go", "Kotlin", "Swift", "C++", "C#",
    "PHP", "1C", "Django", "FastAPI", "React", "Vue", "Angular", "Node.js", "Next.js",
    "Spring Boot", "React Native", "SQL", "PostgreSQL", "Redis", "Kafka", "Data Science",
    "Machine Learning", "Data Engineering", "Data Analytics", "Docker", "Kubernetes", "AWS",
    "Terraform", "Linux", "Backend", "Frontend", "fullstack", "QA", "DevOps", "Android", "iOS",
]

EXPERIENCE_KEYWORDS = {
    "noExperience": ["без опыта", "intern", "internship", "стажер", "стажёр", "junior"],
    "between1And3": ["1-3", "1–3", "middle", "мидл", "middle+"],
    "between3And6": ["3-6", "3–6", "senior", "сеньор", "lead", "тимлид", "team lead"],
    "moreThan6": ["6+", "6 +", "более 6", "more than 6", "principal", "staff"],
}

EMPLOYMENT_KEYWORDS = {
    "FULL": ["полная", "full time", "full-time", "fulltime"],
    "PART": ["частичная", "part time", "part-time", "parttime"],
    "PROJECT": ["проект", "project"],
    "FLY_IN_FLY_OUT": ["вахта", "fly in fly out", "fly-in-fly-out"],
    "SIDE_JOB": ["подработка", "side job", "side-job"],
}

REGION_ALIASES = {
    "Алматы": ["алматы", "алмате", "алмату", "алматой"],
    "Астана": ["астана", "астане", "астану", "астаной", "астаны"],
    "Шымкент": ["шымкент", "шымкенте", "шымкента"],
    "Караганда": ["караганда", "караганде", "караганду", "караганды"],
    "Костанай": ["костанай", "костанае", "костаная"],
    "Павлодар": ["павлодар", "павлодаре", "павлодара"],
    "Атырау": ["атырау", "атыраў", "атырауе"],
    "Актау": ["актау", "актауе", "актауға"],
    "Актобе": ["актобе", "актобе́", "актобе", "актобе́де"],
    "Усть-Каменогорск": ["усть-каменогорск", "усть-каменогорске", "усть каменогорск"],
    "Петропавловск": ["петропавловск", "петропавловске", "петропавловска"],
    "Семей": ["семей", "семее", "семеее", "семее", "семеее"],
}


def _detect_chart_type(question: str) -> str:
    q = question.lower()
    wants_skill_chart = any(w in q for w in ["скилл", "скиллы", "навык", "навыки", "skill", "skills", "стек", "стеки"])
    wants_region_chart = any(w in q for w in ["регион", "регионы", "город", "города", "городам", "region", "regions", "city", "cities"])
    wants_experience_chart = any(w in q for w in ["опыт", "уровень", "грейд", "стаж"])
    wants_employment_chart = any(w in q for w in ["занятост", "формат работы", "тип занятости", "employment"])

    if wants_skill_chart:
        return "skills"
    if any(w in q for w in ["компан", "работодател", "employer", "company"]):
        return "companies"
    if wants_region_chart or any(w in q for w in ["где больше", "по городам"]):
        return "regions"
    if wants_experience_chart:
        return "experience"
    if wants_employment_chart:
        return "employment"
    if any(w in q for w in ["зарплат", "salary", "платит", "оклад", "доход", "деньг"]):
        return "salaries"
    if any(w in q for w in ["тренд", "trend", "месяц", "динамик", "рост", "изменени", "за год"]):
        return "trends"
    return "skills"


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


def _detect_answer_mode(question: str) -> str:
    q = question.lower()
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


def _detect_mentioned_skills(question: str) -> list[str]:
    q = question.lower()
    found: list[str] = []
    for skill in TRACKED_SKILLS:
        token = skill.lower()
        if token in q:
            found.append(skill)
    return found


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


async def _detect_region(question: str, db, source: str = "hh") -> str | None:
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


def _filter_rows_by_mentioned_skills(rows: list[dict], mentioned: list[str]) -> list[dict]:
    if not mentioned:
        return rows
    mentioned_set = set(mentioned)
    return [row for row in rows if row.get("skill") in mentioned_set]


def _source_description(source: str) -> str:
    if source == "hh":
        return "собранная выборка hh.kz"
    if source == "telegram":
        return "собранная выборка Telegram-каналов"
    return "объединённая выборка hh.kz и Telegram-каналов"


async def build_context(db, source: str = "hh") -> str:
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
        f"  - {s['skill']}: {s['avg_salary_kzt']:,} KZT (вакансий: {s['vacancy_count']})"
        for s in salaries
    )
    trends_str = ", ".join(f"{t['month']}: {t['count']}" for t in trends[-6:])
    region_str = ", ".join(f"{row['region']} ({row['vacancy_count']})" for row in regions)
    experience_str = ", ".join(f"{row['label']} ({row['count']})" for row in experience_rows)
    employment_str = ", ".join(f"{row['label']} ({row['count']})" for row in employment_rows)
    company_str = ", ".join(f"{row['company']} ({row['vacancy_count']})" for row in companies)

    return f"""Данные IT-рынка Казахстана по источнику: {_source_description(source)}.

Всего вакансий: {summary['total_vacancies']} | С указанной зарплатой: {summary['with_salary']}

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


async def build_question_specific_context(question: str, db, source: str = "hh") -> str:
    mentioned = _detect_mentioned_skills(question)
    category = _detect_category(question)
    region = await _detect_region(question, db, source)
    experience = _detect_experience(question)
    employment = _detect_employment(question)
    q = question.lower()
    wants_company = any(word in q for word in ["компан", "работодател", "employer", "company"])
    wants_region = any(word in q for word in ["регион", "город", "region", "city", "где"])
    single_skill = mentioned[0] if len(mentioned) == 1 else None

    if not any([mentioned, category, region, experience, employment, wants_company, wants_region]):
        return ""

    skill_rows = await get_top_skills(
        db,
        limit=200,
        source=source,
        region=region,
        experience=experience,
        employment=employment,
    )
    salary_rows = await get_salary_by_skill(
        db,
        limit=200,
        source=source,
        region=region,
        experience=experience,
        employment=employment,
    )
    skill_map = {row["skill"]: row["count"] for row in skill_rows}
    salary_map = {
        row["skill"]: {
            "avg_salary_kzt": row["avg_salary_kzt"],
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
                f"зарплата: {salary['avg_salary_kzt']:,} KZT (выборка: {salary['vacancy_count']})"
            )
        lines.append("  - " + "; ".join(parts))

    filtered_skill_rows = await get_top_skills(
        db,
        limit=8,
        source=source,
        category=category,
        region=region,
        experience=experience,
        employment=employment,
    )
    filtered_salary_rows = await get_salary_by_skill(
        db,
        limit=8,
        source=source,
        category=category,
        region=region,
        experience=experience,
        employment=employment,
    )
    filtered_regions = await get_region_stats(
        db,
        limit=6,
        source=source,
        skill=single_skill,
        category=category,
        experience=experience,
        employment=employment,
    )
    filtered_experience = await get_experience_distribution(
        db,
        source=source,
        region=region,
        skill=single_skill,
        category=category,
        employment=employment,
    )
    filtered_employment = await get_employment_distribution(
        db,
        source=source,
        region=region,
        skill=single_skill,
        category=category,
        experience=experience,
    )
    filtered_companies = await get_company_stats(
        db,
        limit=6,
        source=source,
        region=region,
        skill=single_skill,
        category=category,
        experience=experience,
        employment=employment,
    )
    filtered_trends = await get_monthly_trends(
        db,
        source=source,
        region=region,
        skill=single_skill,
        category=category,
        experience=experience,
        employment=employment,
    )

    if filtered_skill_rows:
        lines.append(
            "Топ навыков в этом срезе: "
            + ", ".join(f"{row['skill']} ({row['count']})" for row in filtered_skill_rows[:5])
        )
    if filtered_salary_rows:
        lines.append(
            "Лидеры по зарплатам в этом срезе: "
            + ", ".join(f"{row['skill']} ({row['avg_salary_kzt']:,} KZT)" for row in filtered_salary_rows[:5])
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


async def build_chart_data(question: str, db, source: str = "hh") -> dict:
    chart_type = _detect_chart_type(question)
    category = _detect_category(question)
    region = await _detect_region(question, db, source)
    experience = _detect_experience(question)
    employment = _detect_employment(question)
    mentioned = _detect_mentioned_skills(question)
    single_skill = mentioned[0] if len(mentioned) == 1 else None

    if chart_type == "salaries":
        data = await get_salary_by_skill(
            db,
            limit=15,
            source=source,
            category=category,
            region=region,
            experience=experience,
            employment=employment,
        )
        data = _filter_rows_by_mentioned_skills(data, mentioned) or data
        return {"type": "salaries", "data": data}

    if chart_type == "trends":
        data = await get_monthly_trends(
            db,
            source=source,
            region=region,
            skill=single_skill,
            category=category,
            experience=experience,
            employment=employment,
        )
        return {"type": "trends", "data": data}

    if chart_type == "regions":
        data = await get_region_stats(
            db,
            limit=12,
            source=source,
            skill=single_skill,
            category=category,
            experience=experience,
            employment=employment,
        )
        return {"type": "regions", "data": data}

    if chart_type == "experience":
        data = await get_experience_distribution(
            db,
            source=source,
            region=region,
            skill=single_skill,
            category=category,
            employment=employment,
        )
        return {"type": "experience", "data": data}

    if chart_type == "employment":
        data = await get_employment_distribution(
            db,
            source=source,
            region=region,
            skill=single_skill,
            category=category,
            experience=experience,
        )
        return {"type": "employment", "data": data}

    if chart_type == "companies":
        data = await get_company_stats(
            db,
            limit=12,
            source=source,
            region=region,
            skill=single_skill,
            category=category,
            experience=experience,
            employment=employment,
        )
        return {"type": "companies", "data": data}

    data = await get_top_skills(
        db,
        limit=20,
        source=source,
        category=category,
        region=region,
        experience=experience,
        employment=employment,
    )
    data = _filter_rows_by_mentioned_skills(data, mentioned) or data
    return {"type": "skills", "data": data}


async def stream_answer(question: str, db, source: str = "hh") -> AsyncIterator[str]:
    context = await build_context(db, source)
    question_context = await build_question_specific_context(question, db, source)
    answer_mode = _detect_answer_mode(question)
    category = _detect_category(question)
    chart_type = _detect_chart_type(question)
    source_hint = f"Источник анализа: {_source_description(source)}."
    focus = (
        f"Категория фокуса: {SKILL_CATEGORY_LABELS[category]} ({category})."
        if category else
        "Категория фокуса: общая."
    )
    mode_hint = {
        "demand": "Сделай краткий обзор спроса и закончи практическим выводом.",
        "salary": "Сделай акцент на зарплатах, размере выборки и относительной разнице между лидерами.",
        "trend": "Сделай акцент на динамике по времени и объясни направление изменения.",
        "comparison": "Сделай сравнение по нескольким метрикам и выведи итог, кто сильнее по данным.",
        "category": "Сделай структурированный ответ по категориям, не смешивай язык, фреймворк и роль.",
        "region": "Сделай акцент на регионах, разнице между городами и распределении спроса.",
        "company": "Сделай акцент на работодателях, количестве вакансий и где есть зарплатные данные.",
        "experience": "Сделай акцент на распределении по уровню опыта и на том, какой уровень преобладает.",
        "employment": "Сделай акцент на формате занятости и на том, какой формат преобладает.",
    }[answer_mode]
    prompt = (
        f"{context}\n\n"
        f"{question_context}\n\n"
        f"{source_hint}\n"
        f"Режим ответа: {answer_mode}.\n"
        f"{focus}\n"
        f"Тип графика: {chart_type}.\n"
        f"Инструкция: {mode_hint}\n\n"
        f"Вопрос: {question}"
    )

    stream = await client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        max_tokens=1024,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        stream=True,
    )

    async for chunk in stream:
        delta = chunk.choices[0].delta.content
        if delta:
            yield delta

    chart = await build_chart_data(question, db, source)
    yield f"\x00CHART\x00{json.dumps(chart, ensure_ascii=False)}"
