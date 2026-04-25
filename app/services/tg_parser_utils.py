import re
from typing import Any

from app.services.vacancy_rules import SKILL_PATTERNS, _is_relevant_vacancy

GROQ_RETRY_BUFFER_SECONDS = 1.0
GROQ_MAX_BACKOFF_SECONDS = 30.0

VACANCY_MARKERS = (
    "вакансия",
    "должность:",
    "вакансия:",
    "ищем",
    "we are looking",
    "join",
    "обязанности:",
    "что делать:",
    "what you will do",
)
IT_TITLE_PATTERN = re.compile(
    r"\b("
    r"backend|frontend|full[ -]?stack|fullstack|python|java|golang|go|rust|node|"
    r"react|vue|angular|flutter|android|ios|mobile|qa|test|sdet|devops|data|ml|ai|"
    r"machine learning|аналитик|разработчик|программист|тестировщик|девопс|"
    r"системн(?:ый|ые)\s+администратор|техническ(?:ой|ая)\s+поддержк"
    r")\b",
    re.IGNORECASE,
)
TG_STRICT_TITLE_PATTERN = re.compile(
    r"\b("
    r"backend|frontend|full[ -]?stack|fullstack|python|java|golang|go|rust|node|"
    r"react|vue|angular|flutter|android|ios|mobile|qa|aqa|test|sdet|devops|data|ml|ai|"
    r"machine learning|techlead|tech lead|team lead|lead developer|"
    r"аналитик|разработчик|программист|тестировщик|девопс|"
    r"системн(?:ый|ые)\s+администратор|техническ(?:ой|ая)\s+поддержк|"
    r"1c|1с|sap|bitrix(?:24)?|битрикс(?:24)?"
    r")\b",
    re.IGNORECASE,
)
AREA_PATTERN = re.compile(
    r"\b(Алматы|Астана|Шымкент|Караганда|Костанай|Павлодар|Атырау|Актау|Актобе|Семей)\b",
    re.IGNORECASE,
)


def _parse_retry_after_seconds(error: Exception) -> float | None:
    text = str(error)
    minutes_match = re.search(r"try again in (\d+)m([\d.]+)s", text, re.IGNORECASE)
    if minutes_match:
        return min(
            int(minutes_match.group(1)) * 60 + float(minutes_match.group(2)) + GROQ_RETRY_BUFFER_SECONDS,
            GROQ_MAX_BACKOFF_SECONDS,
        )

    seconds_match = re.search(r"try again in ([\d.]+)s", text, re.IGNORECASE)
    if seconds_match:
        return min(float(seconds_match.group(1)) + GROQ_RETRY_BUFFER_SECONDS, GROQ_MAX_BACKOFF_SECONDS)

    ms_match = re.search(r"try again in ([\d.]+)ms", text, re.IGNORECASE)
    if ms_match:
        return min(float(ms_match.group(1)) / 1000 + GROQ_RETRY_BUFFER_SECONDS, GROQ_MAX_BACKOFF_SECONDS)

    return None


def _normalize_str(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned or None


def _detect_text_skills(text: str) -> list[str] | None:
    matched: list[str] = []
    seen: set[str] = set()
    for skill_name, pattern in SKILL_PATTERNS:
        if pattern.search(text) and skill_name not in seen:
            matched.append(skill_name)
            seen.add(skill_name)
    return matched or None


def _detect_title_from_text(text: str) -> str | None:
    patterns = (
        r"(?:должность|вакансия)\s*:\s*(.+)",
        r"^\s*([^\n]{4,120})",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if not match:
            continue
        title = re.split(r"[|•\n]", match.group(1), maxsplit=1)[0]
        title = re.sub(r"\s+", " ", title).strip(" -:.,")
        if 3 <= len(title) <= 120:
            return title
    return None


def _detect_company_from_text(text: str) -> str | None:
    match = re.search(r"(?:компания|company)\s*:\s*(.+)", text, re.IGNORECASE)
    if not match:
        return None
    company = re.split(r"[\n|•]", match.group(1), maxsplit=1)[0]
    return _normalize_str(company)


def _detect_area_from_text(text: str) -> str | None:
    match = re.search(r"(?:город|локация|location)\s*:\s*(.+)", text, re.IGNORECASE)
    if match:
        area = re.split(r"[\n|•,]", match.group(1), maxsplit=1)[0]
        normalized = _normalize_str(area)
        if normalized:
            return normalized

    area_match = AREA_PATTERN.search(text)
    if area_match:
        return area_match.group(1)
    return None


def _detect_salary_from_text(text: str) -> tuple[int | None, int | None, str | None]:
    amounts = [
        int(match.group(1).replace(" ", "").replace("\u00a0", ""))
        for match in re.finditer(r"(?:^|[^\d])(\d{1,3}(?:[ \u00a0]\d{3})+|\d{5,7})(?=$|[^\d])", text)
    ]
    if not amounts:
        return None, None, None
    amounts = [value for value in amounts if value >= 100_000]
    if not amounts:
        return None, None, None
    currency = "KZT" if re.search(r"₸|тг|тенге|kzt", text, re.IGNORECASE) else None
    return min(amounts), max(amounts), currency


def _detect_employment_from_text(text: str) -> str | None:
    lowered = text.lower()
    if "проект" in lowered or "project" in lowered:
        return "PROJECT"
    if "part-time" in lowered or "part time" in lowered or "частич" in lowered:
        return "PART"
    if any(token in lowered for token in ("полная занятость", "full-time", "full time", "удален", "remote", "гибрид", "офис")):
        return "FULL"
    return None


def _detect_experience_from_text(text: str) -> str | None:
    lowered = text.lower()
    if any(token in lowered for token in ("intern", "internship", "стажер", "стажёр", "junior")):
        return "noExperience"
    if any(token in lowered for token in ("middle", "middle+", "1-3", "1–3", "1+")):
        return "between1And3"
    if any(token in lowered for token in ("senior", "lead", "team lead", "3-6", "3–6")):
        return "between3And6"
    if any(token in lowered for token in ("principal", "staff", "6+", "more than 6")):
        return "moreThan6"
    return None


def _looks_like_it_vacancy(text: str) -> bool:
    lowered = text.lower()
    if not any(marker in lowered for marker in VACANCY_MARKERS):
        return False
    skills = _detect_text_skills(text) or []
    title = _detect_title_from_text(text) or ""
    return _is_relevant_tg_vacancy(title or text, skills)


def _is_relevant_tg_vacancy(title: str, skills: list[str] | None) -> bool:
    if not title:
        return False
    if not TG_STRICT_TITLE_PATTERN.search(title):
        return False
    return _is_relevant_vacancy(title, skills or []) or bool(skills)


def _fallback_extract_vacancy_data(text: str) -> dict[str, Any] | None:
    if not _looks_like_it_vacancy(text):
        return None

    title = _detect_title_from_text(text)
    if not title or not IT_TITLE_PATTERN.search(title):
        return None

    salary_from, salary_to, currency = _detect_salary_from_text(text)
    return {
        "title": title,
        "company": _detect_company_from_text(text),
        "salary_from": salary_from,
        "salary_to": salary_to,
        "currency": currency,
        "area_name": _detect_area_from_text(text),
        "skills": _detect_text_skills(text),
        "experience": _detect_experience_from_text(text),
        "employment": _detect_employment_from_text(text),
    }
