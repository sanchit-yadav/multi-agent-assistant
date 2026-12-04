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


def _build_redis_client_kwargs(redis_cfg) -> dict:
    kwargs: dict = {
        "encoding": "utf-8",
        "decode_responses": True,
        "socket_connect_timeout": redis_cfg.socket_connect_timeout,
        "socket_timeout": redis_cfg.socket_timeout,
    }
    if redis_cfg.password:
        kwargs["password"] = redis_cfg.password
    if redis_cfg.url.strip().lower().startswith("rediss://") and redis_cfg.ssl_cert_reqs:
        kwargs["ssl_cert_reqs"] = redis_cfg.ssl_cert_reqs
    return kwargs


async def get_redis():
    global _redis, _redis_key
    if time.monotonic() < _redis_retry_after:
        raise ConnectionError("Redis in fallback cooldown")
    loop_id = id(asyncio.get_running_loop())
    redis_cfg = settings.redis
    target_key = (redis_cfg.url, redis_cfg.password, redis_cfg.ssl_cert_reqs, loop_id)
    if _redis is None or _redis_key != target_key:
        _redis = aioredis.from_url(
            redis_cfg.url,
            **_build_redis_client_kwargs(redis_cfg),
        )
        _redis_key = target_key
    return _redis


async def require_shared_redis_in_production() -> None:
    """Fail fast in production if shared Redis is unreachable (never silently degrade across workers)."""
    if not settings.is_production:
        return
    r = await get_redis()
    pong = await r.ping()
    if not pong:
        raise RuntimeError("Shared Redis ping returned empty response in production.")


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


_ATOMIC_INCR_BY_SCRIPT = """
local delta = tonumber(ARGV[1])
local win = tonumber(ARGV[2])
local current = redis.call('INCRBY', KEYS[1], delta)
if current == delta or redis.call('TTL', KEYS[1]) == -1 then
    redis.call('EXPIRE', KEYS[1], win)
end
return current
"""


async def increment_rate_limit(bucket_key: str, window: int | None = None) -> int:
    return await increment_counter_by(bucket_key, 1, window=window)


async def increment_counter_by(bucket_key: str, amount: int = 1, window: int | None = None) -> int:
    win = window if window is not None else settings.rate_limit.window_seconds
    key = f"rl:{bucket_key}"
    delta = max(0, int(amount))
    try:
        r = await get_redis()
        if delta == 0:
            val = await r.get(key)
            return int(val) if val else 0
        result = await r.eval(_ATOMIC_INCR_BY_SCRIPT, 1, key, delta, win)
        return int(result)
    except Exception as e:
        _log_redis_fallback(e)
        async with _get_fallback_lock():
            now = time.time()
            _evict_expired(_fallback_rl, now)
            entry = _fallback_rl.get(key)
            if not entry or now > entry[0]:
                _fallback_rl[key] = (now + win, delta)
                return delta
            expires_at, count = entry
            new_count = count + delta
            _fallback_rl[key] = (expires_at, new_count)
            return new_count


async def decrement_counter(bucket_key: str) -> int:
    key = f"rl:{bucket_key}"
    try:
        r = await get_redis()
        val = await r.decr(key)
        if int(val) <= 0:
            await r.delete(key)
            return 0
        return int(val)
    except Exception as e:
        _log_redis_fallback(e)
        async with _get_fallback_lock():
            entry = _fallback_rl.get(key)
            if not entry:
                return 0
            expires_at, count = entry
            new_count = max(0, count - 1)
            if new_count == 0:
                _fallback_rl.pop(key, None)
            else:
                _fallback_rl[key] = (expires_at, new_count)
            return new_count


async def get_runtime_flag_override(flag_name: str) -> bool | None:
    """Optional Redis override (`flag:<name>` -> 'true'/'false') allowing kill-switch flips without redeploy."""
    key = f"flag:{flag_name}"
    try:
        r = await get_redis()
        raw = await r.get(key)
        if raw is None:
            return None
        low = str(raw).strip().lower()
        if low in ("true", "1", "yes", "on"):
            return True
        if low in ("false", "0", "no", "off"):
            return False
    except Exception:
        return None
    return None
