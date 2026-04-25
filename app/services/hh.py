import asyncio
import json
import logging
import re
from datetime import datetime
from html import unescape
from typing import Any

import httpx

logger = logging.getLogger(__name__)

RETRY_ATTEMPTS = 3
RETRY_BACKOFF = [2, 5]  # секунды между попытками 1→2 и 2→3

from app.services.skill_taxonomy import SKILL_CATEGORY_MAP

INITIAL_STATE_TEMPLATE_ID = "HH-Lux-InitialState"
HH_SEARCH_BASE = "https://almaty.hh.kz"
HH_SEARCH_PATH = "/search/vacancy"
HH_SEARCH_AREA_KAZAKHSTAN = 40
MAX_PAGES_PER_QUERY = 20
DETAIL_FETCH_SLEEP_SECONDS = 0.15
_DETAIL_CACHE_MISS = object()


class HHCaptchaRedirect(RuntimeError):
    pass

# Поиск по технологиям — только в названии вакансии, без мусора
TECH_SEARCH_QUERIES = [
    "Python", "JavaScript", "Java", "Go", "C++", "C#", "PHP",
    "React", "Vue", "Angular", "Node.js", "Django", "FastAPI",
    "DevOps", "Docker", "Kubernetes", "Data Science",
    "Machine Learning", "QA", "Android", "iOS", "1C",
]

SKILL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Python", re.compile(r"\bpython\b", re.I)),
    ("JavaScript", re.compile(r"\bjavascript\b", re.I)),
    ("TypeScript", re.compile(r"\btypescript\b", re.I)),
    ("Java", re.compile(r"(?<!script)\bjava\b", re.I)),
    ("Go", re.compile(r"\bgolang\b|\bgo\s+developer\b|\bgo\s+engineer\b|\bgo\s+разработчик\b|язык\s+go\b|\bна\s+go\b|\bbackend\s+go\b|\bgo\s+backend\b", re.I)),
    ("Kotlin", re.compile(r"\bkotlin\b", re.I)),
    ("Swift", re.compile(r"\bswift\b", re.I)),
    ("C++", re.compile(r"\bc\+\+\b", re.I)),
    ("C#", re.compile(r"(?:[cс]\s*#|\.\s*net|asp\s*\.?\s*net)", re.I)),
    ("PHP", re.compile(r"\bphp\b", re.I)),
    ("Ruby", re.compile(r"\bruby\b", re.I)),
    ("Rust", re.compile(r"\brust\b", re.I)),
    ("React", re.compile(r"\breact\b", re.I)),
    ("Vue", re.compile(r"\bvue(?:\.js)?\b", re.I)),
    ("Angular", re.compile(r"\bangular\b", re.I)),
    ("Node.js", re.compile(r"\bnode(?:\.js)?\b", re.I)),
    ("Django", re.compile(r"\bdjango\b", re.I)),
    ("FastAPI", re.compile(r"\bfastapi\b", re.I)),
    ("DevOps", re.compile(r"\bdevops\b|\bdevsecops\b|\bsre\b", re.I)),
    ("Docker", re.compile(r"\bdocker\b", re.I)),
    ("Kubernetes", re.compile(r"\bkubernetes\b|\bk8s\b", re.I)),
    ("AWS", re.compile(r"\baws\b|amazon web services", re.I)),
    ("Data Science", re.compile(r"\bdata science\b|data scientist|аналитик данных|data analyst", re.I)),
    ("Machine Learning", re.compile(r"\bmachine learning\b|\bml\b|ml engineer|llm|ai engineer|\bartificial intelligence\b", re.I)),
    ("Data Engineering", re.compile(r"\bdata engineer(?:ing)?\b|дата-инженер|инженер данных", re.I)),
    ("BI", re.compile(r"\bbi\b|business intelligence|bi-аналитик|power bi|tableau", re.I)),
    ("Data Analytics", re.compile(r"data analytics|data\s*(?:&|and)\s*analytics|дата-аналитик|веб-аналитик|аналитик базы данных", re.I)),
    ("Frontend", re.compile(r"\bfront[\s-]?end\b", re.I)),
    ("Backend", re.compile(r"\bback[\s-]?end\b", re.I)),
    ("fullstack", re.compile(r"\bfull[\s-]?stack\b", re.I)),
    ("QA", re.compile(r"\bqa\s+engineer\b|\bqa\s+автоматизатор\b|\bqa\s+инженер\b|test automation|тестировщик|автоматизатор тестирования|\bquality assurance engineer\b|\bsdet\b", re.I)),
    ("Android", re.compile(r"\bandroid\b", re.I)),
    ("iOS", re.compile(r"\bios\b", re.I)),
    ("1C", re.compile(r"\b1c\b|1с", re.I)),
    ("SAP", re.compile(r"\bsap\b", re.I)),
    ("Bitrix", re.compile(r"\bbitrix\b", re.I)),
    ("Security", re.compile(r"information security|infosec|cybersecurity|кибербезопас|информационн(?:ой|ая)\s+безопас", re.I)),
    ("System Administration", re.compile(r"system administrator|sysadmin|системный администратор|администратор сервер", re.I)),
    ("System Analysis", re.compile(r"system analyst|системный аналитик", re.I)),
    ("Business Analysis", re.compile(r"business analyst|бизнес-аналитик|аналитик бизнес", re.I)),
    ("Unity", re.compile(r"\bunity\b", re.I)),
    ("SQL", re.compile(r"\bsql\b", re.I)),
    ("PostgreSQL", re.compile(r"\bpostgres(?:ql)?\b", re.I)),
    ("Redis", re.compile(r"\bredis\b", re.I)),
    ("Kafka", re.compile(r"\bkafka\b", re.I)),
    ("Terraform", re.compile(r"\bterraform\b", re.I)),
    ("Linux", re.compile(r"\blinux\b", re.I)),
    ("Spring Boot", re.compile(r"\bspring(?:\s+boot)?\b", re.I)),
    ("React Native", re.compile(r"\breact\s+native\b", re.I)),
    ("Next.js", re.compile(r"\bnext(?:\.js)?\b", re.I)),
    ("GraphQL", re.compile(r"\bgraphql\b", re.I)),
]

IT_TITLE_PATTERN = re.compile(
    r"\b("
    r"developer|engineer|architect|programmer|qa|devops|sre|data|analyst|scientist|"
    r"frontend|backend|fullstack|mobile|android|ios|cto|tech lead|team lead|"
    r"разработчик|инженер|архитектор|аналитик|тестировщик|системный администратор|администратор бд|администратор баз|администратор сервер|"
    r"девопс|дата|программист|тимлид|лид|unity|security|bi|sysadmin"
    r")\b",
    re.I,
)

NON_IT_TITLE_PATTERN = re.compile(
    r"\b("
    r"курьер|водитель|охранник|уборщ|грузчик|кладовщик|санитар|сиделка|"
    r"официант|бармен|повар|кассир|фармацевт|товаровед|геолог|сварщик|"
    r"прораб|логопед|массажист|ветеринар|агроном|зоотехник|риелтор|"
    r"нотариус|архивариус|библиотекар|делопроизводитель|воспитател|"
    r"переводчик|смм|smm.менеджер|"
    r"оператор 1|оператор производства|"
    r"welding engineer|hse engineer|rf.engineer|"
    r"финансовый аналитик|финансовый менеджер|экономист-аналитик|"
    r"офис.менеджер|помощник бухгалтера|ассистент коммерческого|"
    r"менеджер по кадрам|менеджер по продажам|"
    r"преподаватель по бухгалтерск|методолог.*hr|"
    r"специалист по лабораторному|сервисный инженер.*ремонт|"
    r"супервайзер по обеспечению и контролю|"
    r"инженер.{0,5}(асутп|асу тп|геотехн|схемотехн|телемеханик|нормирован)|"
    r"инженер по качеству в|инженер по контролю качества \(ов|"
    r"администратор (магазин|торгов|фитнес|стоматолог|балетн|по работе с клиент)|"
    r"аналитик по продажам|аналитик регулирования|аналитик по мониторингу цб|"
    r"аналитик отдела экономическ|qa\/qc|qc\/qa"
    r")",
    re.I,
)

GENERIC_ONLY_SKILLS = {
    "Backend",
    "Frontend",
    "fullstack",
    "QA",
    "DevOps",
    "Android",
    "iOS",
    "Security",
    "System Administration",
}


def _extract_initial_state(html: str) -> dict[str, Any]:
    pattern = rf'<template[^>]+id="{INITIAL_STATE_TEMPLATE_ID}"[^>]*>(.*?)</template>'
    match = re.search(pattern, html, re.S)
    if not match:
        raise ValueError(f"Template {INITIAL_STATE_TEMPLATE_ID!r} not found")
    return json.loads(unescape(match.group(1)))


async def _fetch_search_state(client: httpx.AsyncClient, query: str, page: int) -> dict[str, Any]:
    last_exc: Exception | None = None
    for attempt in range(RETRY_ATTEMPTS):
        try:
            response = await client.get(
                f"{HH_SEARCH_BASE}{HH_SEARCH_PATH}",
                params={"text": query, "area": HH_SEARCH_AREA_KAZAKHSTAN, "page": page},
            )
            if "/account/captcha" in str(response.url):
                raise HHCaptchaRedirect("HH search was redirected to captcha")
            response.raise_for_status()
            return _extract_initial_state(response.text)
        except Exception as exc:
            last_exc = exc
            if attempt < len(RETRY_BACKOFF):
                wait = RETRY_BACKOFF[attempt]
                logger.warning("HH fetch failed (attempt %d/%d), retrying in %ds: %s", attempt + 1, RETRY_ATTEMPTS, wait, exc)
                await asyncio.sleep(wait)
    raise last_exc


async def _fetch_vacancy_detail(client: httpx.AsyncClient, vacancy_url: str) -> dict[str, Any] | None:
    try:
        response = await client.get(vacancy_url, follow_redirects=False)
        if response.status_code in {301, 302, 303, 307, 308}:
            location = response.headers.get("location", "")
            if "/account/captcha" in location:
                raise HHCaptchaRedirect("HH vacancy detail was redirected to captcha")
            return None
        response.raise_for_status()
        if "/account/captcha" in str(response.url):
            raise HHCaptchaRedirect("HH vacancy detail was redirected to captcha")
        state = _extract_initial_state(response.text)
        return state.get("vacancyView")
    except HHCaptchaRedirect:
        raise
    except Exception:
        return None


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _extract_salary_value(compensation: dict[str, Any], key: str) -> int | None:
    value = compensation.get(key)
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _extract_salary_currency(compensation: dict[str, Any]) -> str | None:
    currency = compensation.get("currencyCode") or compensation.get("currency")
    if isinstance(currency, dict):
        return currency.get("code") or currency.get("name")
    return currency


def _html_to_text(value: str | None) -> str:
    if not value:
        return ""
    text = re.sub(r"<[^>]+>", " ", value)
    text = unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_skills(title: str, description: str, source_query: str | None = None) -> list[str]:
    haystack = f"{title}\n{description}"
    found: list[str] = []

    for skill, pattern in SKILL_PATTERNS:
        if pattern.search(haystack):
            found.append(skill)

    # добавляем source_query только если уже нашли хотя бы один IT-скил
    if source_query and source_query in SKILL_CATEGORY_MAP and source_query not in found and found:
        found.append(source_query)

    return found


def _is_relevant_vacancy(title: str, skills: list[str]) -> bool:
    if NON_IT_TITLE_PATTERN.search(title):
        return False
    if any(skill in SKILL_CATEGORY_MAP for skill in skills):
        return True
    return bool(IT_TITLE_PATTERN.search(title))


def _should_fetch_detail(title: str, skills: list[str], description: str | None) -> bool:
    if description:
        return False
    if not _is_relevant_vacancy(title, skills):
        return False
    if not skills:
        return True
    return all(skill in GENERIC_ONLY_SKILLS for skill in skills) and len(skills) <= 2


def parse_vacancy(
    raw: dict[str, Any],
    detail: dict[str, Any] | None,
    source_query: str | None = None,
) -> dict[str, Any]:
    source = detail or raw
    compensation = (detail or {}).get("compensation") or raw.get("compensation") or {}
    company = source.get("company") or raw.get("company") or {}
    area = source.get("area") or raw.get("area") or {}

    title = str(source.get("name") or raw.get("name") or "")
    description_html = source.get("description")
    description = _html_to_text(description_html)
    skills = _extract_skills(title, description, source_query)

    return {
        "hh_id": str(raw.get("vacancyId") or source.get("vacancyId") or ""),
        "title": title,
        "company": company.get("name"),
        "salary_from": _extract_salary_value(compensation, "from"),
        "salary_to": _extract_salary_value(compensation, "to"),
        "currency": _extract_salary_currency(compensation),
        "area_name": area.get("name"),
        "skills": skills,
        "description": description or None,
        "experience": source.get("workExperience"),
        "employment": source.get("employmentForm"),
        "published_at": _parse_datetime(source.get("publicationDate") or raw.get("creationTime")),
    }


async def fetch_all_tech_vacancies() -> list[dict[str, Any]]:
    vacancies_by_id: dict[str, dict[str, Any]] = {}
    detail_cache: dict[str, dict[str, Any] | None] = {}
    search_requests = 0
    detail_requests = 0
    detail_fetch_blocked = False

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    }

    async with httpx.AsyncClient(timeout=30, headers=headers, follow_redirects=True) as client:
        logger.info("HH parse started: %d queries, up to %d pages each", len(TECH_SEARCH_QUERIES), MAX_PAGES_PER_QUERY)
        for query in TECH_SEARCH_QUERIES:
            query_started_at = datetime.now()
            query_pages = 0
            query_items = 0
            for page in range(MAX_PAGES_PER_QUERY):
                search_requests += 1
                query_pages += 1
                try:
                    state = await _fetch_search_state(client, query, page)
                except Exception as exc:
                    logger.error("HH: gave up on query=%r page=%d after %d attempts: %s", query, page, RETRY_ATTEMPTS, exc)
                    break

                search_state = state.get("vacancySearchResult") or {}
                items = search_state.get("vacancies") or []
                if not items:
                    break
                query_items += len(items)

                for item in items:
                    vacancy_id = str(item.get("vacancyId") or "")
                    if not vacancy_id:
                        continue

                    existing = vacancies_by_id.get(vacancy_id)
                    parsed = parse_vacancy(item, None, query)
                    vacancy_url = ((item.get("links") or {}).get("desktop")) or None
                    should_fetch_detail = (
                        vacancy_url
                        and _should_fetch_detail(parsed["title"], parsed["skills"], parsed["description"])
                        and not (existing and existing.get("description"))
                        and not detail_fetch_blocked
                    )
                    if should_fetch_detail:
                        detail = detail_cache.get(vacancy_id, _DETAIL_CACHE_MISS)
                        if detail is _DETAIL_CACHE_MISS:
                            await asyncio.sleep(DETAIL_FETCH_SLEEP_SECONDS)
                            detail_requests += 1
                            try:
                                detail = await _fetch_vacancy_detail(client, vacancy_url)
                            except HHCaptchaRedirect:
                                detail_fetch_blocked = True
                                detail = None
                                logger.warning(
                                    "HH blocked vacancy details with captcha; skipping all remaining detail fetches for this run"
                                )
                            detail_cache[vacancy_id] = detail
                        if detail:
                            parsed = parse_vacancy(item, detail, query)
                    if not _is_relevant_vacancy(parsed["title"], parsed["skills"]):
                        continue

                    if existing:
                        existing["skills"] = sorted(set((existing.get("skills") or []) + (parsed.get("skills") or [])))
                        if not existing.get("description") and parsed.get("description"):
                            existing["description"] = parsed["description"]
                        if not existing.get("salary_from") and parsed.get("salary_from"):
                            existing["salary_from"] = parsed["salary_from"]
                        if not existing.get("salary_to") and parsed.get("salary_to"):
                            existing["salary_to"] = parsed["salary_to"]
                        if not existing.get("currency") and parsed.get("currency"):
                            existing["currency"] = parsed["currency"]
                        continue

                    vacancies_by_id[vacancy_id] = parsed

                paging = search_state.get("paging") or {}
                last_page = (paging.get("lastPage") or {}).get("page")
                if last_page is not None and page >= min(last_page, MAX_PAGES_PER_QUERY - 1):
                    break

                await asyncio.sleep(0.3)

            logger.info(
                "HH query finished: query=%r pages=%d items=%d elapsed=%.1fs",
                query,
                query_pages,
                query_items,
                (datetime.now() - query_started_at).total_seconds(),
            )

    logger.info(
        "HH parse finished: unique_vacancies=%d search_requests=%d detail_requests=%d",
        len(vacancies_by_id),
        search_requests,
        detail_requests,
    )
    return list(vacancies_by_id.values())
