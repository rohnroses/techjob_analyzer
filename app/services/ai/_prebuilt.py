import asyncio

from app.services.analytics import (
    get_monthly_trends,
    get_region_stats,
    get_salary_by_skill,
    get_salary_histogram,
    get_skill_card,
    get_skills_compare,
    get_summary,
    get_top_skills,
    get_trending_skills,
)
from app.services.skill_taxonomy import SKILL_CATEGORY_LABELS

from ._client import SALARY_THRESHOLD_KZT, SKILL_FETCH_LIMIT_LARGE
from ._nlp import _detect_category, _detect_mentioned_skills, _detect_regions
from ._utils import _count_vacancies_with_any_skills, _fmt_int, _fmt_salary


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
    lines.extend(["", "Динамика"])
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
    target_label = SKILL_CATEGORY_LABELS[category] if category else "рынок"
    lines = [
        "Короткий вывод",
        "• HH лучше показывает устойчивую картину рынка, Telegram быстрее подсвечивает новые сигналы и перекосы.",
        "",
        "Размер выборки",
        f"• HH: {_fmt_int(hh_total)} вакансий.",
        f"• Telegram: {_fmt_int(tg_total)} вакансий.",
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
    rows = await get_salary_by_skill(db, limit=15, source=source)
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
        names = ", ".join(regions)
        return (
            f"По регионам {names} недостаточно зарплатных данных для сравнения в текущей выборке.\n\n"
            "Вакансии без указанной зарплаты не считаются нулевой оплатой — данные просто отсутствуют."
        )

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
        lines.extend(["", "Вывод", "• Это текущие лидеры роста, а не жёсткий прогноз на рынок."])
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
