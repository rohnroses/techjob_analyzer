import asyncio
import json
import re
from typing import AsyncIterator

from groq import AsyncGroq
from sqlalchemy import text

from app.core.config import settings
from app.services.analytics import (
    get_company_stats,
    get_employment_distribution,
    get_experience_distribution,
    get_monthly_trends,
    get_region_stats,
    get_salary_by_skill,
    get_salary_histogram,
    get_skill_breakdown,
    get_skill_card,
    get_skills_compare,
    get_summary,
    get_top_skills,
    get_trending_skills,
)
from app.services.skill_taxonomy import CATEGORY_ORDER, SKILL_CATEGORY_LABELS, get_category_skills, get_skill_category
from app.services.value_labels import EMPLOYMENT_LABELS, EXPERIENCE_LABELS

client = AsyncGroq(api_key=settings.GROQ_API_KEY)

SKILL_FETCH_LIMIT = 200
SKILL_FETCH_LIMIT_LARGE = 300
SALARY_TOP_LIMIT = 15
SALARY_THRESHOLD_KZT = 800_000
SHORT_LIST_LIMIT = 6

SYSTEM_PROMPT = """Ты — аналитик IT-рынка труда Казахстана. У тебя есть данные из собранной выборки вакансий hh.kz, Telegram-каналов или их комбинации, а не полный индекс рынка.
Отвечай только на основе предоставленных данных. Будь конкретным — называй цифры.
Не выдавай показатели выборки за полный объём рынка. Если пользователь спрашивает так, будто это весь рынок, аккуратно уточни, что вывод сделан по собранной выборке.
Если в вакансии не указана зарплата, трактуй это как пропуск в данных, а не как нулевую или низкую зарплату. Не делай вывод "в регионе низкие зарплаты" только из-за большого числа вакансий без зарплаты.
Если вопрос узкий, сначала отвечай по ближайшей релевантной категории или навыку из контекста.
Не повторяй один и тот же шаблон ответа. Меняй структуру в зависимости от вопроса:
- для спроса: дай лидеров, короткий вывод и практическую интерпретацию;
- для зарплат: назови лидеров, разницу между ними и оговори размер выборки;
- для трендов: опиши направление динамики и самый заметный сдвиг;
- для сравнения: сравни по нескольким метрикам и сделай вывод;
- для категорий: явно разделяй языки, фреймворки, данные, инфраструктуру и специализации.
Если данных мало, прямо скажи, что выборка маленькая, но всё равно дай лучший доступный вывод.
Если в вопросе есть регион, уровень опыта, формат занятости или компания, используй именно этот срез, а не общий рынок.
Пиши в plain text с переносами строк. Не используй markdown-жирность, таблицы и англоязычные заголовки вроде Demand или Conclusion.
Если вопрос про сравнение, используй структуру:
Короткий вывод

Спрос
• ...

Зарплаты
• ...

Динамика
• ...

Вывод
• ...
Используй канонические названия навыков из данных: Python, Go, Java, FastAPI, Django и т.д.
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
    "Terraform", "Linux", "Backend", "Frontend", "Fullstack", "QA", "DevOps", "Android", "iOS",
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


def _detect_mentioned_skills(question: str) -> list[str]:
    q = question.lower()
    found: list[str] = []
    for skill in TRACKED_SKILLS:
        token = re.escape(skill.lower())
        pattern = rf"(?<![a-zа-я0-9]){token}(?![a-zа-я0-9])"
        if re.search(pattern, q):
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


async def _detect_regions(question: str, db, source: str = "hh") -> list[str]:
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


def _detect_source_mentions(question: str) -> list[str]:
    q = question.lower()
    found: list[str] = []
    if "hh" in q:
        found.append("hh")
    if "telegram" in q or "тг" in q:
        found.append("telegram")
    return found


def _filter_rows_by_mentioned_skills(rows: list[dict], mentioned: list[str]) -> list[dict]:
    if not mentioned:
        return rows
    mentioned_set = set(mentioned)
    return [row for row in rows if row.get("skill") in mentioned_set]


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


def _chunk_text(text: str, chunk_size: int = 220) -> list[str]:
    if len(text) <= chunk_size:
        return [text]

    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + chunk_size)
        if end < len(text):
            split_at = text.rfind("\n", start, end)
            if split_at <= start:
                split_at = text.rfind(" ", start, end)
            if split_at > start:
                end = split_at + (1 if text[split_at] == "\n" else 0)
        chunks.append(text[start:end])
        start = end
    return [chunk for chunk in chunks if chunk]


def _postprocess_stream_chunk(chunk: str) -> str:
    cleaned = chunk.replace("**", "")
    replacements = {
        "skill mentions": "упоминаний навыков",
        "спиксы": "пики",
        "роста динамики": "роста",
        "в нашем сценарии": "в нашей выборке",
        "в нашем фокусе с Данными": "в data-сегменте выборки",
    }
    for old, new in replacements.items():
        cleaned = cleaned.replace(old, new)
    return cleaned


async def _stream_prebuilt_text(text: str) -> AsyncIterator[str]:
    for chunk in _chunk_text(text, chunk_size=64):
        yield chunk
        await asyncio.sleep(0.08)


async def _stream_llm_text(prompt: str) -> AsyncIterator[str]:
    stream = await client.chat.completions.create(
        model=settings.GROQ_CHAT_MODEL,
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
            yield _postprocess_stream_chunk(delta)


def _fmt_int(value: int | None) -> str:
    if value is None:
        return "нет данных"
    return f"{value:,}".replace(",", " ")


def _fmt_salary(value: int | None) -> str:
    if value is None:
        return "нет данных"
    return f"{_fmt_int(value)} KZT"


async def _count_vacancies_with_any_skills(db, skills: list[str], source: str = "hh") -> int:
    if not skills:
        return 0

    query = """
        SELECT COUNT(*)
        FROM vacancies
        WHERE skills IS NOT NULL
          AND EXISTS (
              SELECT 1
              FROM unnest(skills) AS skill
              WHERE skill = ANY(:skills)
          )
    """
    params: dict[str, object] = {"skills": skills}
    if source and source != "all":
        query += "\n  AND source = :source"
        params["source"] = source

    result = await db.execute(text(query), params)
    return int(result.scalar() or 0)


async def _top_skills_in_high_salary_vacancies(db, source: str, threshold_kzt: int = SALARY_THRESHOLD_KZT, limit: int = 8) -> list[dict]:
    query = f"""
        WITH salary_vacancies AS (
            SELECT skills
            FROM vacancies
            WHERE skills IS NOT NULL
              AND (
                CASE
                    WHEN currency = 'KZT' THEN (COALESCE(salary_from, salary_to) + COALESCE(salary_to, salary_from)) / 2.0
                    WHEN currency = 'USD' THEN (COALESCE(salary_from, salary_to) + COALESCE(salary_to, salary_from)) / 2.0 * {settings.CURRENCY_USD_TO_KZT}
                    WHEN currency = 'RUR' THEN (COALESCE(salary_from, salary_to) + COALESCE(salary_to, salary_from)) / 2.0 * {settings.CURRENCY_RUB_TO_KZT}
                    ELSE NULL
                END
              ) >= :threshold
    """
    params: dict[str, object] = {"threshold": threshold_kzt, "limit": limit}
    if source and source != "all":
        query += "\n AND source = :source"
        params["source"] = source
    query += """
        )
        SELECT skill AS label, COUNT(*) AS value
        FROM salary_vacancies, unnest(skills) AS skill
        WHERE skill IS NOT NULL AND skill != ''
        GROUP BY skill
        ORDER BY value DESC, skill
        LIMIT :limit
    """
    result = await db.execute(text(query), params)
    return [{"label": row.label, "value": int(row.value)} for row in result]


async def _build_hype_answer(db, source: str) -> str:
    hype_skills = ["Machine Learning", "Data Science", "Data Engineering", "Data Analytics"]
    compare_rows, summary = await asyncio.gather(
        get_skills_compare(db, hype_skills, source=source),
        get_summary(db, source=source),
    )
    compare_rows = [row for row in compare_rows if row["vacancy_count"] > 0]
    segment_vacancies = await _count_vacancies_with_any_skills(db, hype_skills, source=source)

    if not compare_rows:
        return (
            "По текущей выборке нельзя уверенно оценить хайп вокруг AI/ML.\n\n"
            "Сегмент слишком мал или данных по нему недостаточно, чтобы делать вывод о пузыре."
        )

    leaders = sorted(compare_rows, key=lambda row: row["vacancy_count"], reverse=True)
    fastest = sorted(
        compare_rows,
        key=lambda row: (row["monthly_trend"][-1]["count"] if row["monthly_trend"] else 0),
        reverse=True,
    )
    top = leaders[0]
    total_vacancies = int(summary["total_vacancies"])
    share_pct = round(segment_vacancies / total_vacancies * 100, 1) if total_vacancies else 0.0

    lines = [
        "Короткий вывод",
        "• По текущей выборке явного пузыря вокруг AI/ML не видно. Скорее это растущий, но пока не доминирующий сегмент.",
        "",
        "Размер сегмента",
        f"• В выборке { _fmt_int(segment_vacancies) } вакансий из { _fmt_int(total_vacancies) } содержат AI/ML или data-навыки. Это около {share_pct}%.",
        f"• Самый заметный навык в этом сегменте: {top['skill']} ({_fmt_int(top['vacancy_count'])} вакансий).",
        "",
        "Спрос и зарплаты",
    ]

    for row in leaders[:3]:
        lines.append(
            f"• {row['skill']}: {_fmt_int(row['vacancy_count'])} вакансий, "
            f"средняя {_fmt_salary(row['avg_salary_kzt'])}, медиана {_fmt_salary(row['median_salary_kzt'])}."
        )

    lines.extend([
        "",
        "Динамика",
    ])

    for row in fastest[:3]:
        trend_tail = ", ".join(f"{point['month']}: {point['count']}" for point in row["monthly_trend"][-3:])
        lines.append(f"• {row['skill']}: {trend_tail}.")

    lines.extend([
        "",
        "Ограничение выборки",
        "• По этой выборке можно говорить только о признаках роста или хайпа, но не доказывать наличие пузыря.",
        "",
        "Вывод",
        "• Сейчас AI/ML выглядит как заметный нишевый сегмент с ростом спроса, а не как перегретый массовый рынок.",
    ])
    return "\n".join(lines)


async def _build_source_answer(question: str, db, source: str) -> str:
    mentioned = _detect_mentioned_skills(question)
    category = _detect_category(question)
    q = question.lower()
    skill = mentioned[0] if len(mentioned) == 1 else None

    hh_summary, tg_summary = await asyncio.gather(
        get_summary(db, source="hh"),
        get_summary(db, source="telegram"),
    )

    if skill:
        hh_skills, tg_skills, hh_salaries, tg_salaries = await asyncio.gather(
            get_top_skills(db, limit=SKILL_FETCH_LIMIT_LARGE, source="hh"),
            get_top_skills(db, limit=SKILL_FETCH_LIMIT_LARGE, source="telegram"),
            get_salary_by_skill(db, limit=SKILL_FETCH_LIMIT_LARGE, source="hh"),
            get_salary_by_skill(db, limit=SKILL_FETCH_LIMIT_LARGE, source="telegram"),
        )

        hh_count = next((row["count"] for row in hh_skills if row["skill"] == skill), 0)
        tg_count = next((row["count"] for row in tg_skills if row["skill"] == skill), 0)
        hh_salary = next((row for row in hh_salaries if row["skill"] == skill), None)
        tg_salary = next((row for row in tg_salaries if row["skill"] == skill), None)

        lines = [
            "Короткий вывод",
            f"• По навыку {skill} HH даёт более устойчивую картину, а Telegram показывает более шумный и быстрый сигнал.",
            "",
            "Спрос",
            f"• HH: {_fmt_int(hh_count)} вакансий по {skill}.",
            f"• Telegram: {_fmt_int(tg_count)} вакансий по {skill}.",
            "",
            "Зарплаты",
            f"• HH: средняя {_fmt_salary(hh_salary['avg_salary_kzt']) if hh_salary else 'нет данных'}, медиана {_fmt_salary(hh_salary['median_salary_kzt']) if hh_salary else 'нет данных'}.",
            f"• Telegram: средняя {_fmt_salary(tg_salary['avg_salary_kzt']) if tg_salary else 'нет данных'}, медиана {_fmt_salary(tg_salary['median_salary_kzt']) if tg_salary else 'нет данных'}.",
            "",
            "Вывод",
            "• HH лучше подходит для устойчивой аналитики по спросу и зарплатам, а Telegram полезнее как ранний, но менее надёжный сигнал.",
        ]
        return "\n".join(lines)

    if "сильнее всего растут" in q and ("telegram" in q or "тг" in q):
        tg_trending = await get_trending_skills(db, source="telegram", limit=5)
        lines = [
            "Короткий вывод",
            "• В Telegram важнее быстрые всплески, чем абсолютный объём.",
            "",
            "Лидеры роста",
        ]
        for row in tg_trending[:5]:
            lines.append(f"• {row['skill']}: сейчас {_fmt_int(row['current_count'])}, раньше {_fmt_int(row['previous_count'])}, рост {row['delta_pct']}%.")
        lines.extend([
            "",
            "Вывод",
            "• Telegram лучше использовать как ранний сигнал, а не как главный источник для устойчивых выводов по рынку.",
        ])
        return "\n".join(lines)

    hh_total = int(hh_summary["total_vacancies"])
    tg_total = int(tg_summary["total_vacancies"])
    hh_label = "HH"
    tg_label = "Telegram"
    target_label = SKILL_CATEGORY_LABELS[category] if category else "рынок"
    lines = [
        "Короткий вывод",
        "• HH лучше показывает устойчивую картину рынка, Telegram быстрее подсвечивает новые сигналы и перекосы.",
        "",
        "Размер выборки",
        f"• {hh_label}: {_fmt_int(hh_total)} вакансий.",
        f"• {tg_label}: {_fmt_int(tg_total)} вакансий.",
        "",
        "Как это читать",
        f"• Для темы «{target_label}» HH лучше использовать как базовый слой аналитики.",
        "• Telegram полезнее для ранних сигналов, но там выше шум и меньше структурированных зарплатных данных.",
        "",
        "Вывод",
        "• Telegram здесь стоит читать как дополнительный сигнал, а не как замену HH.",
    ]
    return "\n".join(lines)


async def _build_undervalued_answer(db, source: str) -> str:
    skill_rows = await get_top_skills(db, limit=SKILL_FETCH_LIMIT_LARGE, source=source)
    salary_rows = await get_salary_by_skill(db, limit=100, source=source)
    count_map = {row["skill"]: row["count"] for row in skill_rows}
    candidates = []
    for row in salary_rows:
        demand = count_map.get(row["skill"], 0)
        if demand < 5:
            continue
        score = row["median_salary_kzt"] / max(demand, 1)
        candidates.append({**row, "demand": demand, "score": score})
    candidates.sort(key=lambda row: row["score"], reverse=True)
    top = candidates[:5]
    if not top:
        return "По текущей выборке нельзя уверенно назвать недооценённые навыки: данных недостаточно."

    lines = [
        "Короткий вывод",
        "• Здесь «недооценённые» — это навыки с сильной медианной зарплатой при умеренном спросе в нашей выборке.",
        "",
        "Кандидаты",
    ]
    for row in top:
        lines.append(
            f"• {row['skill']}: спрос {_fmt_int(row['demand'])}, медиана {_fmt_salary(row['median_salary_kzt'])}, средняя {_fmt_salary(row['avg_salary_kzt'])}."
        )
    lines.extend([
        "",
        "Вывод",
        "• Это не окончательный вердикт по рынку, а shortlist навыков, где зарплата выглядит сильной относительно объёма спроса.",
    ])
    return "\n".join(lines)


async def _build_top_median_salary_answer(db, source: str) -> str:
    rows = await get_salary_by_skill(db, limit=SALARY_TOP_LIMIT, source=source)
    rows = [row for row in rows if row["vacancy_count"] > 0 and row["median_salary_kzt"] > 0]
    rows.sort(key=lambda row: (row["median_salary_kzt"], row["vacancy_count"]), reverse=True)
    top = rows[:5]
    if not top:
        return "По текущей выборке недостаточно данных, чтобы показать лидеров по медианной зарплате."

    lines = [
        "Короткий вывод",
        f"• Самая высокая медианная зарплата в текущей выборке у {top[0]['skill']}.",
        "",
        "Лидеры по медианной зарплате",
    ]
    for row in top:
        lines.append(
            f"• {row['skill']}: медиана {_fmt_salary(row['median_salary_kzt'])}, "
            f"средняя {_fmt_salary(row['avg_salary_kzt'])}, "
            f"выборка {_fmt_int(row['vacancy_count'])} вакансий."
        )
    lines.extend([
        "",
        "Вывод",
        "• Здесь важно смотреть именно на медиану: она лучше сглаживает выбросы, чем средняя зарплата.",
    ])
    return "\n".join(lines)


async def _build_salary_gap_answer(db, source: str) -> str:
    rows = await get_salary_by_skill(db, limit=50, source=source)
    rows = [row for row in rows if row["vacancy_count"] > 0 and row["avg_salary_kzt"] > 0 and row["median_salary_kzt"] > 0]
    enriched = []
    for row in rows:
        gap = row["avg_salary_kzt"] - row["median_salary_kzt"]
        if gap <= 0:
            continue
        enriched.append({**row, "gap_kzt": gap})
    enriched.sort(key=lambda row: (row["gap_kzt"], row["vacancy_count"]), reverse=True)
    top = enriched[:5]
    if not top:
        return "По текущей выборке недостаточно данных, чтобы показать навыки с самым большим разрывом между средней и медианной зарплатой."

    lines = [
        "Короткий вывод",
        f"• Самый большой разрыв между средней и медианной зарплатой сейчас у {top[0]['skill']}.",
        "",
        "Навыки с самым большим разрывом",
    ]
    for row in top:
        lines.append(
            f"• {row['skill']}: средняя {_fmt_salary(row['avg_salary_kzt'])}, "
            f"медиана {_fmt_salary(row['median_salary_kzt'])}, "
            f"разрыв {_fmt_salary(row['gap_kzt'])}, "
            f"выборка {_fmt_int(row['vacancy_count'])} вакансий."
        )
    lines.extend([
        "",
        "Вывод",
        "• Большой разрыв обычно означает, что среднюю зарплату тянут вверх отдельные высокие офферы, а медиана показывает более типичный уровень.",
    ])
    return "\n".join(lines)


async def _build_salary_histogram_answer(db, source: str) -> str:
    rows = await get_salary_histogram(db, source=source)
    rows = [row for row in rows if row["count"] > 0]
    if not rows:
        return "По текущей выборке недостаточно данных, чтобы показать распределение вакансий по зарплатным диапазонам."

    leader = max(rows, key=lambda row: row["count"])
    total = sum(row["count"] for row in rows)

    lines = [
        "Короткий вывод",
        f"• Больше всего вакансий с указанной зарплатой сейчас в диапазоне {leader['bucket']}.",
        "",
        "Распределение по диапазонам",
    ]
    for row in rows:
        lines.append(f"• {row['bucket']}: {_fmt_int(row['count'])} вакансий.")
    lines.extend([
        "",
        "Вывод",
        f"• Всего в этом распределении {_fmt_int(total)} вакансий с указанной зарплатой.",
    ])
    return "\n".join(lines)


async def _build_structured_region_salary_answer(question: str, db, source: str) -> str | None:
    q = question.lower()
    if not any(word in q for word in ["зарплат", "salary", "оклад", "плат", "доход"]):
        return None

    regions = await _detect_regions(question, db, source)
    if len(regions) < 2:
        return None

    mentioned = _detect_mentioned_skills(question)
    category = _detect_category(question)
    single_skill = mentioned[0] if len(mentioned) == 1 else None
    region_rows = await get_region_stats(
        db,
        limit=50,
        source=source,
        skill=single_skill,
        category=category,
    )
    region_map = {row["region"]: row for row in region_rows}
    selected = [region_map[region] for region in regions if region in region_map and region_map[region]["avg_salary_kzt"] > 0]
    if len(selected) < 2:
        return None

    selected.sort(key=lambda row: row["avg_salary_kzt"], reverse=True)
    leader = selected[0]
    runner_up = selected[1]
    diff = leader["avg_salary_kzt"] - runner_up["avg_salary_kzt"]
    focus = single_skill if single_skill else SKILL_CATEGORY_LABELS[category] if category else "этому срезу"

    lines = [
        "Короткий вывод",
        f"• По {focus} выше зарплаты в {leader['region']}.",
        "",
        "Сравнение по регионам",
    ]
    for row in selected:
        lines.append(
            f"• {row['region']}: средняя {_fmt_salary(row['avg_salary_kzt'])}, "
            f"медиана {_fmt_salary(row['median_salary_kzt'])}, "
            f"зарплата указана в {_fmt_int(row['with_salary'])} из {_fmt_int(row['vacancy_count'])} вакансий."
        )
    lines.extend([
        "",
        "Вывод",
        f"• Разница по средней зарплате между этими регионами составляет {_fmt_salary(diff)}.",
        "• Вакансии без зарплаты здесь означают только пропуск в данных и не считаются нулевой оплатой.",
    ])
    return "\n".join(lines)


async def _build_related_answer(question: str, db, source: str) -> str:
    mentioned = _detect_mentioned_skills(question)
    skill = mentioned[0] if mentioned else None
    if not skill:
        return "Не удалось определить навык, вокруг которого нужно строить связанный стек."

    card = await get_skill_card(db, skill, source=source)
    related = card["related_skills"][:5]
    q = question.lower()
    is_recommendation = any(word in q for word in ["добавить", "усилить", "улучшить", "прокачать", "учить рядом"])

    if not related:
        return f"По текущей выборке недостаточно данных, чтобы показать связанный стек вокруг {skill}."

    top_three = related[:3]
    if is_recommendation:
        top_labels = ", ".join(row["skill"] for row in top_three)
        lines = [
            "Короткий вывод",
            f"• Для {skill} сильнее всего усиливают позицию смежные навыки: {top_labels}.",
            "",
            "3 навыка для усиления",
        ]
        for row in top_three:
            lines.append(f"• {row['skill']}: встречается вместе с {skill} в {_fmt_int(row['count'])} вакансиях.")
        lines.extend([
            "",
            "Вывод",
            f"• Это самые частые соседние навыки вокруг {skill} в текущей выборке вакансий.",
        ])
        return "\n".join(lines)

    top_labels = ", ".join(row["skill"] for row in related[:3])
    lines = [
        "Короткий вывод",
        f"• Вместе с {skill} чаще всего встречаются {top_labels}.",
        "",
        "Чаще всего вместе с этим навыком идут",
    ]
    for row in related:
        lines.append(f"• {row['skill']}: {_fmt_int(row['count'])} вакансий.")
    lines.extend([
        "",
        "Вывод",
        f"• Для {skill} рынок чаще всего ожидает не один навык в изоляции, а стек из нескольких связанных технологий.",
    ])
    return "\n".join(lines)


async def _build_speculative_answer(question: str, db, source: str) -> str:
    q = question.lower()
    mentioned = _detect_mentioned_skills(question)

    if "стоит ли вообще учить" in q and len(mentioned) == 1:
        skill = mentioned[0]
        compare = await get_skills_compare(db, [skill], source=source)
        row = compare[0] if compare else None
        if not row:
            return f"По текущей выборке данных по {skill} недостаточно, чтобы честно ответить на вопрос."
        trend_tail = ", ".join(f"{point['month']}: {point['count']}" for point in row["monthly_trend"][-3:])
        return "\n".join([
            "Короткий вывод",
            f"• По текущей выборке {skill} всё ещё выглядит жизнеспособным навыком, а не исчезающей технологией.",
            "",
            "Данные",
            f"• Спрос: {_fmt_int(row['vacancy_count'])} вакансий.",
            f"• Зарплаты: средняя {_fmt_salary(row['avg_salary_kzt'])}, медиана {_fmt_salary(row['median_salary_kzt'])}.",
            f"• Динамика: {trend_tail or 'нет данных'}.",
            "",
            "Вывод",
            f"• Учить {skill} имеет смысл, если он совпадает с твоим направлением. Надёжнее смотреть на связанный стек, а не на один навык в изоляции.",
        ])

    if "хорошая ставка" in q and len(mentioned) == 1:
        skill = mentioned[0]
        trend = await get_monthly_trends(db, source=source, skill=skill)
        rows = await get_salary_by_skill(db, limit=SKILL_FETCH_LIMIT_LARGE, source=source)
        salary = next((row for row in rows if row["skill"] == skill), None)
        trend_tail = ", ".join(f"{point['month']}: {point['count']}" for point in trend[-4:])
        return "\n".join([
            "Короткий вывод",
            f"• По текущей выборке {skill} выглядит скорее сильной ставкой, чем перегретым навыком.",
            "",
            "Данные",
            f"• Динамика: {trend_tail or 'нет данных'}.",
            f"• Зарплаты: средняя {_fmt_salary(salary['avg_salary_kzt']) if salary else 'нет данных'}, медиана {_fmt_salary(salary['median_salary_kzt']) if salary else 'нет данных'}.",
            "",
            "Вывод",
            "• По этой выборке видно сильный спрос, но не признаки явного перегрева.",
        ])

    if "номер 1" in q or "через 6 месяцев" in q:
        trending = await get_trending_skills(db, source=source, limit=5)
        if not trending:
            return "По текущей выборке недостаточно данных, чтобы осторожно оценить лидеров ближайших месяцев."
        lines = [
            "Короткий вывод",
            "• Технологию номер 1 через 6 месяцев честно не предсказать, но можно посмотреть на лидеров текущего роста.",
            "",
            "Лидеры роста",
        ]
        for row in trending[:5]:
            lines.append(f"• {row['skill']}: сейчас {_fmt_int(row['current_count'])}, раньше {_fmt_int(row['previous_count'])}, рост {row['delta_pct']}%.")
        lines.extend([
            "",
            "Вывод",
            "• Это текущие лидеры роста, а не жёсткий прогноз на рынок.",
        ])
        return "\n".join(lines)

    if any(word in q for word in ["исчез", "стагниру", "пада"]):
        tracked_skills = ["React", "Vue", "Angular", "Java", "Go", "PHP", "1C", "Kotlin", "Swift", "Node.js", "Django", "FastAPI"]
        compare_rows = await get_skills_compare(db, tracked_skills, source=source)
        rows = []
        for row in compare_rows:
            trend = row["monthly_trend"]
            current = trend[-1]["count"] if trend else 0
            previous = trend[-2]["count"] if len(trend) > 1 else 0
            rows.append((row["skill"], current - previous))
        rows.sort(key=lambda item: item[1])
        weakest = rows[:5]
        lines = [
            "Короткий вывод",
            "• По текущей выборке нет признаков, что технология прямо исчезает, но есть навыки со слабой недавней динамикой.",
            "",
            "Слабая динамика",
        ]
        for label, delta in weakest:
            lines.append(f"• {label}: изменение за последние месяцы {delta:+d}.")
        lines.extend([
            "",
            "Вывод",
            "• Это список навыков с самым слабым текущим импульсом роста, а не доказательство их исчезновения.",
        ])
        return "\n".join(lines)

    return "По текущей выборке можно дать только осторожную оценку, а не жёсткий прогноз."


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


def _source_description(source: str) -> str:
    if source == "hh":
        return "собранная выборка hh.kz"
    if source == "telegram":
        return "собранная выборка Telegram-каналов"
    return "объединённая выборка hh.kz и Telegram-каналов"


async def build_context(db, source: str = "hh") -> str:
    from app.core.cache import cache_get, cache_set

    cache_key = f"ai_context:{source}"
    cached = await cache_get(cache_key)
    if cached is not None:
        return cached

    top_skills = await get_top_skills(db, limit=20, source=source)
    grouped_skills = await get_skill_breakdown(db, limit_per_category=6, source=source)
    salaries = await get_salary_by_skill(db, limit=SALARY_TOP_LIMIT, source=source)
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


async def build_question_specific_context(question: str, db, source: str = "hh") -> str:
    mentioned = _detect_mentioned_skills(question)
    category = _detect_category(question)
    region = await _detect_region(question, db, source)
    regions = await _detect_regions(question, db, source)
    experience = _detect_experience(question)
    employment = _detect_employment(question)
    q = question.lower()
    is_hype_question = _is_hype_question(question)
    wants_company = any(word in q for word in ["компан", "работодател", "employer", "company"])
    wants_region = any(word in q for word in ["регион", "город", "region", "city", "где"])
    wants_salary = any(word in q for word in ["зарплат", "salary", "оклад", "плат", "доход"])
    single_skill = mentioned[0] if len(mentioned) == 1 else None

    if not any([mentioned, category, region, experience, employment, wants_company, wants_region, is_hype_question]):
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

    if is_hype_question:
        hype_skills = [skill for skill in ["Machine Learning", "Data Science", "Data Engineering", "Data Analytics"] if skill_map.get(skill) or salary_map.get(skill)]
        if hype_skills:
            hype_compare = await get_skills_compare(db, hype_skills, source=source)
            total_mentions = sum(row["count"] for row in skill_rows)
            ai_ml_total = sum(row["vacancy_count"] for row in hype_compare)
            lines.append("Сигналы по AI/ML и data-направлению:")
            lines.append(
                f"  - В выбранном AI/ML и data-сегменте {ai_ml_total} упоминаний навыков "
                f"из {total_mentions} всех упоминаний навыков в этом срезе."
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

    filtered_skill_rows = await get_top_skills(db, limit=8, source=source, category=category, region=region, experience=experience, employment=employment)
    filtered_salary_rows = await get_salary_by_skill(db, limit=8, source=source, category=category, region=region, experience=experience, employment=employment)
    filtered_regions = await get_region_stats(db, limit=SHORT_LIST_LIMIT, source=source, skill=single_skill, category=category, experience=experience, employment=employment)
    filtered_experience = await get_experience_distribution(db, source=source, region=region, skill=single_skill, category=category, employment=employment)
    filtered_employment = await get_employment_distribution(db, source=source, region=region, skill=single_skill, category=category, experience=experience)
    filtered_companies = await get_company_stats(db, limit=SHORT_LIST_LIMIT, source=source, region=region, skill=single_skill, category=category, experience=experience, employment=employment)
    filtered_trends = await get_monthly_trends(db, source=source, region=region, skill=single_skill, category=category, experience=experience, employment=employment)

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


async def build_chart_data(question: str, db, source: str = "hh") -> dict:
    chart_type = _detect_chart_type(question)
    category = _detect_category(question)
    region = await _detect_region(question, db, source)
    experience = _detect_experience(question)
    employment = _detect_employment(question)
    mentioned = _detect_mentioned_skills(question)
    single_skill = mentioned[0] if len(mentioned) == 1 else None

    if _is_hype_question(question):
        hype_skills = [skill for skill in ["Machine Learning", "Data Science", "Data Engineering", "Data Analytics"]]
        data = await get_skills_compare(db, hype_skills, source=source)
        data = [row for row in data if row["vacancy_count"] > 0]
        if data:
            return {"type": "skill_compare", "data": data}

    if chart_type == "generic_bar":
        generic_chart = await _build_generic_bar_chart(question, db, source)
        if generic_chart is not None:
            return generic_chart

    if chart_type == "salary_histogram":
        data = await get_salary_histogram(
            db,
            source=source,
            region=region,
            experience=experience,
            employment=employment,
        )
        return {"type": "salary_histogram", "data": data}

    if chart_type == "related_skills" and single_skill:
        card = await get_skill_card(db, single_skill, source=source)
        return {"type": "skills", "data": card["related_skills"]}

    if chart_type == "skill_compare" and len(mentioned) >= 2:
        data = await get_skills_compare(db, mentioned[:8], source=source)
        return {"type": "skill_compare", "data": data}

    if chart_type == "salaries":
        data = await get_salary_by_skill(
            db,
            limit=SALARY_TOP_LIMIT,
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
    if _is_hype_question(question):
        answer = await _build_hype_answer(db, source)
        async for chunk in _stream_prebuilt_text(answer):
            yield chunk
        chart = await build_chart_data(question, db, source)
        yield f"\x00CHART\x00{json.dumps(chart, ensure_ascii=False)}"
        return

    if _is_related_question(question):
        answer = await _build_related_answer(question, db, source)
        async for chunk in _stream_prebuilt_text(answer):
            yield chunk
        chart = await build_chart_data(question, db, source)
        yield f"\x00CHART\x00{json.dumps(chart, ensure_ascii=False)}"
        return

    if _is_source_ambiguity_question(question):
        answer = await _build_source_answer(question, db, source)
        async for chunk in _stream_prebuilt_text(answer):
            yield chunk
        chart = await build_chart_data(question, db, source)
        yield f"\x00CHART\x00{json.dumps(chart, ensure_ascii=False)}"
        return

    q_lower = question.lower()
    if _detect_chart_type(question) == "salary_histogram":
        answer = await _build_salary_histogram_answer(db, source)
        async for chunk in _stream_prebuilt_text(answer):
            yield chunk
        chart = await build_chart_data(question, db, source)
        yield f"\x00CHART\x00{json.dumps(chart, ensure_ascii=False)}"
        return

    if any(word in q_lower for word in ["разрыв", "gap", "отрыв", "между средней и медианной", "между средн", "между медиан"]):
        answer = await _build_salary_gap_answer(db, source)
        async for chunk in _stream_prebuilt_text(answer):
            yield chunk
        chart = await build_chart_data(question, db, source)
        yield f"\x00CHART\x00{json.dumps(chart, ensure_ascii=False)}"
        return

    if "медиан" in q_lower and any(word in q_lower for word in ["зарплат", "salary", "оплач"]):
        answer = await _build_top_median_salary_answer(db, source)
        async for chunk in _stream_prebuilt_text(answer):
            yield chunk
        chart = await build_chart_data(question, db, source)
        yield f"\x00CHART\x00{json.dumps(chart, ensure_ascii=False)}"
        return

    structured_region_salary_answer = await _build_structured_region_salary_answer(question, db, source)
    if structured_region_salary_answer is not None:
        async for chunk in _stream_prebuilt_text(structured_region_salary_answer):
            yield chunk
        chart = await build_chart_data(question, db, source)
        yield f"\x00CHART\x00{json.dumps(chart, ensure_ascii=False)}"
        return

    if "недооцен" in question.lower():
        answer = await _build_undervalued_answer(db, source)
        async for chunk in _stream_prebuilt_text(answer):
            yield chunk
        chart = await build_chart_data(question, db, source)
        yield f"\x00CHART\x00{json.dumps(chart, ensure_ascii=False)}"
        return

    if _is_speculative_question(question):
        answer = await _build_speculative_answer(question, db, source)
        async for chunk in _stream_prebuilt_text(answer):
            yield chunk
        chart = await build_chart_data(question, db, source)
        yield f"\x00CHART\x00{json.dumps(chart, ensure_ascii=False)}"
        return

    context = await build_context(db, source)
    question_context = await build_question_specific_context(question, db, source)
    answer_mode = _detect_answer_mode(question)
    category = _detect_category(question)
    chart_type = _detect_chart_type(question)
    mentioned_skills = _detect_mentioned_skills(question)
    source_hint = f"Источник анализа: {_source_description(source)}."
    mentioned_skills_hint = (
        f"Упомянутые навыки: {', '.join(mentioned_skills)}."
        if mentioned_skills
        else "Упомянутые навыки: нет."
    )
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
        "hype": "Оцени признаки хайпа или перегрева осторожно: опирайся на спрос, динамику и размер выборки. Не делай категоричных выводов вроде 'пузыря точно нет' или 'пузырь точно есть'.",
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
        f"{mentioned_skills_hint}\n"
        f"Режим ответа: {answer_mode}.\n"
        f"{focus}\n"
        f"Тип графика: {chart_type}.\n"
        f"Инструкция: {mode_hint}\n"
        "Если вопрос про пузырь, перегрев, хайп, недооценённость или переоценённость, "
        "не подменяй его обычным рейтингом навыков. Сначала оцени размер сегмента, затем динамику, "
        "затем ограничение выборки, и только потом дай осторожный вывод.\n"
        "Сделай ответ компактным и user-friendly. Между разделами оставляй пустую строку. "
        "Используй короткие списки с маркером '•'. Не пиши всё одним полотном.\n\n"
        f"Вопрос: {question}"
    )

    async for chunk in _stream_llm_text(prompt):
        yield chunk

    chart = await build_chart_data(question, db, source)
    yield f"\x00CHART\x00{json.dumps(chart, ensure_ascii=False)}"
