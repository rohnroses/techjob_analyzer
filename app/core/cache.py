import asyncio
import json
from typing import Any

import redis.asyncio as aioredis

from app.core.config import settings

_redis: aioredis.Redis | None = None


def get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    return _redis


async def close_redis() -> None:
    global _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None


async def cache_get(key: str) -> Any | None:
    value = await get_redis().get(key)
    return json.loads(value) if value else None


async def cache_set(key: str, value: Any, ttl: int = 300) -> None:
    await get_redis().setex(key, ttl, json.dumps(value))


async def cache_delete(key: str) -> None:
    await get_redis().delete(key)


async def cache_clear_pattern(pattern: str) -> None:
    redis = get_redis()
    cursor = 0
    while True:
        cursor, keys = await redis.scan(cursor, match=pattern, count=100)
        if keys:
            await redis.delete(*keys)
        if cursor == 0:
            break


async def is_rate_limited(key: str, limit: int, window_seconds: int) -> bool:
    redis = get_redis()
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, window_seconds)
    return count > limit


async def cache_get_or_set(key: str, fn, ttl: int = 300) -> Any:
    cached = await cache_get(key)
    if cached is not None:
        return cached

    lock_key = f"lock:{key}"
    redis = get_redis()
    acquired = await redis.set(lock_key, "1", nx=True, ex=10)

    if acquired:
        try:
            result = await fn()
            await cache_set(key, result, ttl)
            return result
        finally:
            await redis.delete(lock_key)
    else:
        # другой запрос считает — ждём и берём из кэша
        for _ in range(10):
            await asyncio.sleep(0.5)
            cached = await cache_get(key)
            if cached is not None:
                return cached
        # если так и не появилось — считаем сами без записи в кэш
        return await fn()
