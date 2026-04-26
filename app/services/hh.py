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
from app.services.vacancy_rules import GENERIC_ONLY_SKILLS, SKILL_PATTERNS, is_relevant_vacancy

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
    # Languages
    "Python", "JavaScript", "TypeScript", "Java", "Go", "Kotlin",
    "Swift", "C++", "C#", ".NET", "PHP", "Ruby", "Rust", "1C",
    # Frameworks & platforms
    "Django", "FastAPI", "Spring Boot", "React", "Vue", "Angular",
    "Node.js", "React Native", "Next.js", "GraphQL", "Bitrix",
    # Data
    "Data Science", "Machine Learning", "Data Engineering",
    "PostgreSQL", "Redis", "Kafka",
    # Infrastructure
    "DevOps", "Docker", "Kubernetes", "AWS", "Terraform", "Linux",
    # Roles
    "QA", "Android", "iOS", "Unity", "SAP",
    "Системный аналитик", "Бизнес-аналитик",
]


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


def _should_fetch_detail(title: str, skills: list[str], description: str | None) -> bool:
    if description:
        return False
    if not is_relevant_vacancy(title, skills):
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
                    if not is_relevant_vacancy(parsed["title"], parsed["skills"]):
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
