import json
from typing import Optional
import redis.asyncio as aioredis
from core.config import settings
from core.logger import logger

_redis = None
MEMORY_TTL = 3600
CACHE_TTL = 300
MAX_MESSAGES = 20

async def get_redis():
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(settings.redis_url, encoding="utf-8", decode_responses=True)
        logger.info("Redis connected")
    return _redis

async def save_hot_memory(session_id: str, agent: str, history: list):
    r = await get_redis()
    await r.setex(f"memory:{session_id}:{agent}", MEMORY_TTL, json.dumps(history[-MAX_MESSAGES:]))

async def load_hot_memory(session_id: str, agent: str) -> list:
    r = await get_redis()
    raw = await r.get(f"memory:{session_id}:{agent}")
    return json.loads(raw) if raw else []

async def get_rate_limit_count(session_id: str) -> int:
    r = await get_redis()
    count = await r.get(f"rl:{session_id}")
    return int(count) if count else 0

async def increment_rate_limit(session_id: str, window: int = 3600) -> int:
    r = await get_redis()
    key = f"rl:{session_id}"
    count = await r.incr(key)
    if count == 1:
        await r.expire(key, window)
    return count