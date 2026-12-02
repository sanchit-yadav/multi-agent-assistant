import asyncio
import json
import time

import redis.asyncio as aioredis

from core.config import settings
from core.logger import logger

_redis = None
_redis_warned = False
_redis_retry_after = 0.0
_fallback_lock = asyncio.Lock()
_fallback_memory: dict[str, tuple[float, list]] = {}
_fallback_rl: dict[str, tuple[float, int]] = {}

MEMORY_TTL = 3600
CACHE_TTL = 300
MAX_MESSAGES = 20
MAX_FALLBACK_KEYS = 2000
REDIS_BACKOFF_SECONDS = 15.0

_ATOMIC_INCR_SCRIPT = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
elseif redis.call('TTL', KEYS[1]) == -1 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
end
return current
"""


async def get_redis():
    global _redis
    if time.monotonic() < _redis_retry_after:
        raise ConnectionError("Redis in fallback cooldown")
    if _redis is None:
        _redis = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=1.0,
            socket_timeout=1.0,
        )
    return _redis


def _log_redis_fallback(exc: Exception):
    global _redis_warned, _redis_retry_after
    _redis_retry_after = time.monotonic() + REDIS_BACKOFF_SECONDS
    if not _redis_warned:
        logger.warning(f"Redis unavailable ({exc}); using in-memory fallback")
        _redis_warned = True


def _evict_expired(store: dict, now: float):
    expired = [k for k, (exp, _) in store.items() if now > exp]
    for k in expired:
        store.pop(k, None)
    if len(store) > MAX_FALLBACK_KEYS:
        overflow = len(store) - MAX_FALLBACK_KEYS
        for k in list(store.keys())[:overflow]:
            store.pop(k, None)


async def check_redis_health() -> str:
    try:
        r = await get_redis()
        await r.ping()
        return "ok"
    except Exception as e:
        return f"error: {str(e)[:40]}"


async def save_hot_memory(user_id: str, session_id: str, agent: str, history: list):
    key = f"memory:{user_id}:{session_id}:{agent}"
    trimmed = history[-MAX_MESSAGES:]
    try:
        r = await get_redis()
        await r.setex(key, MEMORY_TTL, json.dumps(trimmed))
    except Exception as e:
        _log_redis_fallback(e)
        async with _fallback_lock:
            now = time.time()
            _evict_expired(_fallback_memory, now)
            _fallback_memory[key] = (now + MEMORY_TTL, trimmed)


async def load_hot_memory(user_id: str, session_id: str, agent: str) -> list:
    key = f"memory:{user_id}:{session_id}:{agent}"
    try:
        r = await get_redis()
        raw = await r.get(key)
        return json.loads(raw) if raw else []
    except Exception as e:
        _log_redis_fallback(e)
        async with _fallback_lock:
            entry = _fallback_memory.get(key)
            if not entry:
                return []
            expires_at, data = entry
            if time.time() > expires_at:
                _fallback_memory.pop(key, None)
                return []
            return list(data)


async def clear_hot_memory(user_id: str, session_id: str) -> int:
    prefix = f"memory:{user_id}:{session_id}:"
    deleted = 0
    async with _fallback_lock:
        for k in [key for key in _fallback_memory if key.startswith(prefix)]:
            _fallback_memory.pop(k, None)
            deleted += 1
    try:
        r = await get_redis()
        keys = await r.keys(f"{prefix}*")
        if keys:
            deleted += await r.delete(*keys)
    except Exception as e:
        _log_redis_fallback(e)
        if deleted == 0:
            raise
    return deleted


async def get_rate_limit_count(bucket_key: str) -> int:
    key = f"rl:{bucket_key}"
    try:
        r = await get_redis()
        count = await r.get(key)
        return int(count) if count else 0
    except Exception as e:
        _log_redis_fallback(e)
        async with _fallback_lock:
            entry = _fallback_rl.get(key)
            if not entry:
                return 0
            expires_at, count = entry
            if time.time() > expires_at:
                _fallback_rl.pop(key, None)
                return 0
            return count


async def increment_rate_limit(bucket_key: str, window: int = 3600) -> int:
    key = f"rl:{bucket_key}"
    try:
        r = await get_redis()
        result = await r.eval(_ATOMIC_INCR_SCRIPT, 1, key, window)
        return int(result)
    except Exception as e:
        _log_redis_fallback(e)
        async with _fallback_lock:
            now = time.time()
            _evict_expired(_fallback_rl, now)
            entry = _fallback_rl.get(key)
            if not entry or now > entry[0]:
                _fallback_rl[key] = (now + window, 1)
                return 1
            expires_at, count = entry
            new_count = count + 1
            _fallback_rl[key] = (expires_at, new_count)
            return new_count
