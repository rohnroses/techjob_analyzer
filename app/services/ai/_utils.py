import logging

from sqlalchemy import text

from app.core.config import settings

from ._client import SALARY_THRESHOLD_KZT

logger = logging.getLogger(__name__)


def _fmt_int(value: int | None) -> str:
    if value is None:
        return "нет данных"
    return f"{value:,}".replace(",", " ")


def _fmt_salary(value: int | None) -> str:
    if value is None:
        return "нет данных"
    return f"{_fmt_int(value)} KZT"


def _source_description(source: str) -> str:
    if source == "hh":
        return "собранная выборка hh.kz"
    if source == "telegram":
        return "собранная выборка Telegram-каналов"
    return "объединённая выборка hh.kz и Telegram-каналов"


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


def _filter_rows_by_mentioned_skills(rows: list[dict], mentioned: list[str]) -> list[dict]:
    if not mentioned:
        return rows
    mentioned_set = set(mentioned)
    return [row for row in rows if row.get("skill") in mentioned_set]


async def _count_vacancies_with_any_skills(db, skills: list[str], source: str = "all") -> int:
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


async def _top_skills_in_high_salary_vacancies(
    db,
    source: str,
    threshold_kzt: int = SALARY_THRESHOLD_KZT,
    limit: int = 8,
) -> list[dict]:
    usd = float(settings.CURRENCY_USD_TO_KZT)
    rub = float(settings.CURRENCY_RUB_TO_KZT)
    query = f"""
        WITH salary_vacancies AS (
            SELECT skills
            FROM vacancies
            WHERE skills IS NOT NULL
              AND (
                CASE
                    WHEN currency = 'KZT' THEN (COALESCE(salary_from, salary_to) + COALESCE(salary_to, salary_from)) / 2.0
                    WHEN currency = 'USD' THEN (COALESCE(salary_from, salary_to) + COALESCE(salary_to, salary_from)) / 2.0 * {usd:.6f}
                    WHEN currency = 'RUR' THEN (COALESCE(salary_from, salary_to) + COALESCE(salary_to, salary_from)) / 2.0 * {rub:.6f}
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
    rows = [{"label": row.label, "value": int(row.value)} for row in result]
    if not rows:
        logger.warning(
            "_top_skills_in_high_salary_vacancies: no results for threshold=%d source=%s",
            threshold_kzt,
            source,
        )
    return rows
