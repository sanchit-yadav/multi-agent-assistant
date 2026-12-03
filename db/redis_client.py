import asyncio
import json
import time

import redis.asyncio as aioredis

from core.config import settings
from core.logger import logger

_redis = None
_redis_key: tuple[str, int] | None = None
_redis_warned = False
_redis_retry_after = 0.0
_fallback_locks: dict[int, asyncio.Lock] = {}
_fallback_memory: dict[str, tuple[float, list]] = {}
_fallback_rl: dict[str, tuple[float, int]] = {}


def _get_fallback_lock() -> asyncio.Lock:
    loop_id = id(asyncio.get_running_loop())
    lock = _fallback_locks.get(loop_id)
    if lock is None:
        if len(_fallback_locks) > settings.redis.fallback_lock_cap:
            _fallback_locks.clear()
        lock = asyncio.Lock()
        _fallback_locks[loop_id] = lock
    return lock


MEMORY_TTL = settings.redis.memory_ttl_seconds
CACHE_TTL = settings.redis.cache_ttl_seconds
MAX_MESSAGES = settings.redis.max_messages
MAX_FALLBACK_KEYS = settings.redis.max_fallback_keys
REDIS_BACKOFF_SECONDS = settings.redis.backoff_seconds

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
    global _redis, _redis_key
    if time.monotonic() < _redis_retry_after:
        raise ConnectionError("Redis in fallback cooldown")
    loop_id = id(asyncio.get_running_loop())
    target_key = (settings.redis_url, loop_id)
    if _redis is None or _redis_key != target_key:
        _redis = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=settings.redis.socket_connect_timeout,
            socket_timeout=settings.redis.socket_timeout,
        )
        _redis_key = target_key
    return _redis


def _log_redis_fallback(exc: Exception):
    global _redis_warned, _redis_retry_after
    _redis_retry_after = time.monotonic() + settings.redis.backoff_seconds
    if not _redis_warned:
        logger.warning(f"Redis unavailable ({exc}); using in-memory fallback")
        _redis_warned = True


def _evict_expired(store: dict, now: float):
    expired = [k for k, (exp, _) in store.items() if now > exp]
    for k in expired:
        store.pop(k, None)
    max_keys = settings.redis.max_fallback_keys
    if len(store) > max_keys:
        overflow = len(store) - max_keys
        oldest = sorted(store.items(), key=lambda item: item[1][0])[:overflow]
        for k, _ in oldest:
            store.pop(k, None)


async def close_redis():
    global _redis, _redis_key
    if _redis is not None:
        client = _redis
        key = _redis_key
        _redis = None
        _redis_key = None
        if key and key[1] == id(asyncio.get_running_loop()):
            try:
                await asyncio.wait_for(client.aclose(), timeout=settings.redis.close_timeout)
            except Exception:
                pass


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
        async with _get_fallback_lock():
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
        async with _get_fallback_lock():
            entry = _fallback_memory.get(key)
            if not entry:
                return []
            expires_at, data = entry
            if time.time() > expires_at:
                _fallback_memory.pop(key, None)
                return []
            return list(data)


async def clear_hot_memory(user_id: str, session_id: str | None = None) -> int:
    prefix = f"memory:{user_id}:{session_id}:" if session_id else f"memory:{user_id}:"
    deleted = 0
    async with _get_fallback_lock():
        for k in [key for key in _fallback_memory if key.startswith(prefix)]:
            _fallback_memory.pop(k, None)
            deleted += 1
    try:
        r = await get_redis()
        keys = [k async for k in r.scan_iter(match=f"{prefix}*")]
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
        async with _get_fallback_lock():
            entry = _fallback_rl.get(key)
            if not entry:
                return 0
            expires_at, count = entry
            if time.time() > expires_at:
                _fallback_rl.pop(key, None)
                return 0
            return count


async def increment_rate_limit(bucket_key: str, window: int | None = None) -> int:
    win = window if window is not None else settings.rate_limit.window_seconds
    key = f"rl:{bucket_key}"
    try:
        r = await get_redis()
        result = await r.eval(_ATOMIC_INCR_SCRIPT, 1, key, win)
        return int(result)
    except Exception as e:
        _log_redis_fallback(e)
        async with _get_fallback_lock():
            now = time.time()
            _evict_expired(_fallback_rl, now)
            entry = _fallback_rl.get(key)
            if not entry or now > entry[0]:
                _fallback_rl[key] = (now + win, 1)
                return 1
            expires_at, count = entry
            new_count = count + 1
            _fallback_rl[key] = (expires_at, new_count)
            return new_count
