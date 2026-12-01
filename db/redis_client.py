import json
import time

import redis.asyncio as aioredis

from core.config import settings
from core.logger import logger

_redis = None
_redis_warned = False
_fallback_memory: dict[str, tuple[float, list]] = {}
_fallback_rl: dict[str, tuple[float, int]] = {}

MEMORY_TTL = 3600
CACHE_TTL = 300
MAX_MESSAGES = 20


async def get_redis():
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
        )
    return _redis


def _log_redis_fallback(exc: Exception):
    global _redis_warned
    if not _redis_warned:
        logger.warning(f"Redis unavailable ({exc}); using in-memory fallback")
        _redis_warned = True


async def check_redis_health() -> str:
    try:
        r = await get_redis()
        await r.ping()
        return "ok"
    except Exception as e:
        return f"error: {str(e)[:40]}"


async def save_hot_memory(session_id: str, agent: str, history: list):
    key = f"memory:{session_id}:{agent}"
    trimmed = history[-MAX_MESSAGES:]
    try:
        r = await get_redis()
        await r.setex(key, MEMORY_TTL, json.dumps(trimmed))
    except Exception as e:
        _log_redis_fallback(e)
        _fallback_memory[key] = (time.time() + MEMORY_TTL, trimmed)


async def load_hot_memory(session_id: str, agent: str) -> list:
    key = f"memory:{session_id}:{agent}"
    try:
        r = await get_redis()
        raw = await r.get(key)
        return json.loads(raw) if raw else []
    except Exception as e:
        _log_redis_fallback(e)
        entry = _fallback_memory.get(key)
        if not entry:
            return []
        expires_at, data = entry
        if time.time() > expires_at:
            _fallback_memory.pop(key, None)
            return []
        return list(data)


async def clear_hot_memory(session_id: str):
    prefix = f"memory:{session_id}:"
    for k in [key for key in _fallback_memory if key.startswith(prefix)]:
        _fallback_memory.pop(k, None)
    try:
        r = await get_redis()
        keys = await r.keys(f"{prefix}*")
        if keys:
            await r.delete(*keys)
    except Exception as e:
        _log_redis_fallback(e)


async def get_rate_limit_count(session_id: str) -> int:
    key = f"rl:{session_id}"
    try:
        r = await get_redis()
        count = await r.get(key)
        return int(count) if count else 0
    except Exception as e:
        _log_redis_fallback(e)
        entry = _fallback_rl.get(key)
        if not entry:
            return 0
        expires_at, count = entry
        if time.time() > expires_at:
            _fallback_rl.pop(key, None)
            return 0
        return count


async def increment_rate_limit(session_id: str, window: int = 3600) -> int:
    key = f"rl:{session_id}"
    try:
        r = await get_redis()
        count = await r.incr(key)
        if count == 1:
            await r.expire(key, window)
        return count
    except Exception as e:
        _log_redis_fallback(e)
        now = time.time()
        entry = _fallback_rl.get(key)
        if not entry or now > entry[0]:
            _fallback_rl[key] = (now + window, 1)
            return 1
        expires_at, count = entry
        new_count = count + 1
        _fallback_rl[key] = (expires_at, new_count)
        return new_count
