import asyncio
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import redis.asyncio as aioredis
from groq import RateLimitError
from telethon import TelegramClient

from app.core.config import settings
from app.services.vacancy_rules import SKILL_PATTERNS, is_relevant_vacancy
from app.services.tg_parser_utils import (
    _fallback_extract_vacancy_data,
    _is_relevant_tg_vacancy,
    _looks_like_it_vacancy,
    _normalize_str,
    _parse_retry_after_seconds,
)

logger = logging.getLogger(__name__)

TG_PARSE_MODEL = settings.GROQ_PARSE_MODEL
MESSAGE_LIMIT_PER_CHANNEL = 200
MESSAGE_LOOKBACK_HOURS = 72
AI_PARSE_CONCURRENCY = 2
GROQ_MAX_RETRIES = 4
TG_LAST_RUN_CACHE_KEY = "tg_parser:last_run_at"

TG_SYSTEM_PROMPT = """Ты анализируешь посты Telegram-каналов с вакансиями.
Определи, является ли текст конкретной IT-вакансией. Если это не вакансия, верни is_vacancy=false.

Если это вакансия, извлеки поля:
- title: краткое название вакансии
- company: компания или null
- salary_from: целое число или null
- salary_to: целое число или null
- currency: код валюты или null
- area_name: город или регион вакансии из текста, например Алматы, Астана, Шымкент, или null
- skills: список ключевых навыков
- experience: строго одно из noExperience | between1And3 | between3And6 | moreThan6 | null
- employment: строго одно из FULL | PART | PROJECT | null

Верни только JSON-объект без пояснений:
{
  "is_vacancy": true,
  "title": "Backend Developer",
  "company": "Acme",
  "salary_from": 500000,
  "salary_to": 800000,
  "currency": "KZT",
  "area_name": "Алматы",
  "skills": ["Python", "FastAPI", "PostgreSQL"],
  "experience": "between1And3",
  "employment": "FULL"
}"""

ALLOWED_EXPERIENCE = {"noExperience", "between1And3", "between3And6", "moreThan6"}
ALLOWED_EMPLOYMENT = {"FULL", "PART", "PROJECT"}


def _strip_code_fences(value: str) -> str:
    cleaned = value.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _normalize_skills(value: Any) -> list[str] | None:
    if not isinstance(value, list):
        return None
    skills: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            continue
        skill = item.strip()
        if not skill:
            continue
        key = skill.casefold()
        if key in seen:
            continue
        seen.add(key)
        skills.append(skill)
    return skills or None


def _normalize_int(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        digits = re.sub(r"[^\d]", "", value)
        if digits:
            try:
                return int(digits)
            except ValueError:
                return None
    return None


def _normalize_enum(value: Any, allowed: set[str]) -> str | None:
    normalized = value.strip() if isinstance(value, str) else None
    if normalized not in allowed:
        return None
    return normalized


def _match_to_taxonomy(raw_skills: list[str] | None) -> list[str] | None:
    if not raw_skills:
        return None
    matched: list[str] = []
    seen: set[str] = set()
    for raw in raw_skills:
        for skill_name, pattern in SKILL_PATTERNS:
            if pattern.search(raw) and skill_name not in seen:
                matched.append(skill_name)
                seen.add(skill_name)
                break
    return matched or None


def _build_source_id(channel: str, message_id: int) -> str:
    channel_key = channel.lstrip("@")
    return f"{channel_key}:{message_id}"



async def _extract_vacancy_data(text: str) -> dict[str, Any] | None:
    from app.services.ai import client as groq_client

    for attempt in range(1, GROQ_MAX_RETRIES + 1):
        try:
            response = await groq_client.chat.completions.create(
                model=TG_PARSE_MODEL,
                temperature=0,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": TG_SYSTEM_PROMPT},
                    {"role": "user", "content": text},
                ],
            )
            content = response.choices[0].message.content or "{}"
            payload = json.loads(_strip_code_fences(content))

            if not payload.get("is_vacancy"):
                fallback = _fallback_extract_vacancy_data(text)
                return fallback

            title = _normalize_str(payload.get("title"))
            if not title:
                fallback = _fallback_extract_vacancy_data(text)
                return fallback

            return {
                "title": title,
                "company": _normalize_str(payload.get("company")),
                "salary_from": _normalize_int(payload.get("salary_from")),
                "salary_to": _normalize_int(payload.get("salary_to")),
                "currency": _normalize_str(payload.get("currency")),
                "area_name": _normalize_str(payload.get("area_name")),
                "skills": _match_to_taxonomy(_normalize_skills(payload.get("skills"))),
                "experience": _normalize_enum(payload.get("experience"), ALLOWED_EXPERIENCE),
                "employment": _normalize_enum(payload.get("employment"), ALLOWED_EMPLOYMENT),
            }
        except RateLimitError as exc:
            if attempt == GROQ_MAX_RETRIES:
                fallback = _fallback_extract_vacancy_data(text)
                if fallback:
                    logger.warning("TG parser used fallback extraction after Groq rate limit")
                    return fallback
                raise
            retry_after = _parse_retry_after_seconds(exc) or min(2 ** attempt, 30.0)
            logger.warning("TG parser hit Groq rate limit, retrying in %.1fs (attempt %d/%d)", retry_after, attempt, GROQ_MAX_RETRIES)
            await asyncio.sleep(retry_after)
        except json.JSONDecodeError:
            fallback = _fallback_extract_vacancy_data(text)
            if fallback:
                logger.warning("TG parser used fallback extraction after invalid Groq JSON")
                return fallback
            raise


async def _parse_message(channel: str, message) -> dict[str, Any] | None:
    if message.fwd_from is not None:
        return None

    text = (message.raw_text or "").strip()
    if not text:
        return None

    extracted = await _extract_vacancy_data(text)
    if not extracted:
        return None
    if not _is_relevant_tg_vacancy(extracted["title"], extracted["skills"] or []):
        return None

    return {
        "source": "telegram",
        "source_id": _build_source_id(channel, message.id),
        "tg_channel": channel,
        "hh_id": None,
        "title": extracted["title"],
        "company": extracted["company"],
        "salary_from": extracted["salary_from"],
        "salary_to": extracted["salary_to"],
        "currency": extracted["currency"],
        "area_name": extracted["area_name"],
        "skills": extracted["skills"],
        "description": text,
        "experience": extracted["experience"],
        "employment": extracted["employment"],
        "published_at": message.date,
    }


async def _parse_message_with_limit(channel: str, message, semaphore: asyncio.Semaphore) -> dict[str, Any] | None:
    async with semaphore:
        return await _parse_message(channel, message)


async def _collect_channel_messages(client: TelegramClient, channel: str, cutoff: datetime) -> list[Any]:
    messages: list[Any] = []

    async def _iter():
        async for message in client.iter_messages(channel, limit=MESSAGE_LIMIT_PER_CHANNEL):
            message_date = message.date
            if message_date is None:
                continue
            if message_date.tzinfo is None:
                message_date = message_date.replace(tzinfo=timezone.utc)
            if message_date < cutoff:
                break
            messages.append(message)

    await asyncio.wait_for(_iter(), timeout=60)

    return messages


async def fetch_tg_vacancies() -> list[dict[str, Any]]:
    if not settings.TELEGRAM_API_ID or not settings.TELEGRAM_API_HASH:
        logger.warning("Telegram parser skipped: TELEGRAM_API_ID or TELEGRAM_API_HASH is not configured")
        return []

    if not settings.TELEGRAM_CHANNELS:
        return []

    session_path = Path(settings.TELEGRAM_SESSION_PATH)
    session_path.parent.mkdir(parents=True, exist_ok=True)

    redis = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    client = TelegramClient(str(session_path), settings.TELEGRAM_API_ID, settings.TELEGRAM_API_HASH)
    await client.connect()

    try:
        if not await client.is_user_authorized():
            raise RuntimeError(
                "Telegram session is not authorized. Initialize the Telethon session file before running parser tasks."
            )

        last_run_ts = await redis.get(TG_LAST_RUN_CACHE_KEY)
        cutoff = (
            datetime.fromisoformat(last_run_ts)
            if isinstance(last_run_ts, str) and last_run_ts
            else datetime.now(timezone.utc) - timedelta(hours=MESSAGE_LOOKBACK_HOURS)
        )
        if cutoff.tzinfo is None:
            cutoff = cutoff.replace(tzinfo=timezone.utc)

        parsed_by_source_id: dict[str, dict[str, Any]] = {}
        semaphore = asyncio.Semaphore(AI_PARSE_CONCURRENCY)
        collected_at = datetime.now(timezone.utc)
        any_channel_failed = False

        for channel in settings.TELEGRAM_CHANNELS:
            try:
                messages = await _collect_channel_messages(client, channel, cutoff)
            except Exception:
                logger.exception("Failed to read Telegram channel %s", channel)
                any_channel_failed = True
                continue

            tasks = [_parse_message_with_limit(channel, message, semaphore) for message in messages]
            for parsed in await asyncio.gather(*tasks, return_exceptions=True):
                if isinstance(parsed, Exception):
                    logger.error("Failed to parse Telegram message from %s: %s", channel, parsed)
                    continue
                if not parsed:
                    continue
                parsed_by_source_id[parsed["source_id"]] = parsed

        if any_channel_failed:
            # Don't advance the cutoff — next run will retry from the same point.
            # Upsert handles re-processing of already-seen messages safely.
            logger.warning("Some Telegram channels failed; last_run_ts not advanced to avoid missing messages")
        else:
            await redis.set(TG_LAST_RUN_CACHE_KEY, collected_at.isoformat(), ex=86400 * 7)

        return list(parsed_by_source_id.values())
    finally:
        await client.disconnect()
        await redis.aclose()
