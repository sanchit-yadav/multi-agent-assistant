import asyncio
import math
import threading
import time

import httpx
import requests

from core.config import settings
from core.logger import logger
from core.pydantic_schemas import ALLOWED_OVERPASS_CATEGORIES

NOMINATIM = settings.maps.nominatim_url
OVERPASS = settings.maps.overpass_url
HEADERS = {"User-Agent": settings.maps.user_agent}

_OSM_LOCK = threading.Lock()
_ASYNC_OSM_LOCK: asyncio.Lock | None = None
_ASYNC_OSM_LOOP: int | None = None
_last_nominatim_call = 0.0
_NOMINATIM_MIN_INTERVAL = settings.maps.nominatim_min_interval
_CACHE_TTL = settings.maps.cache_ttl_seconds
_MAX_CACHE_ENTRIES = settings.maps.cache_max_entries
_MAPS_CACHE: dict[tuple, tuple[float, object]] = {}
_HTTP_SESSION: requests.Session | None = None
_ASYNC_CLIENT: httpx.AsyncClient | None = None
_ASYNC_CLIENT_LOOP: int | None = None
_ORIG_REQUESTS_GET = requests.get
_ORIG_REQUESTS_POST = requests.post


def _get_async_lock() -> asyncio.Lock:
    global _ASYNC_OSM_LOCK, _ASYNC_OSM_LOOP
    loop_id = id(asyncio.get_running_loop())
    if _ASYNC_OSM_LOCK is None or _ASYNC_OSM_LOOP != loop_id:
        _ASYNC_OSM_LOCK = asyncio.Lock()
        _ASYNC_OSM_LOOP = loop_id
    return _ASYNC_OSM_LOCK


def _get_async_client() -> httpx.AsyncClient:
    global _ASYNC_CLIENT, _ASYNC_CLIENT_LOOP
    loop_id = id(asyncio.get_running_loop())
    if _ASYNC_CLIENT is None or _ASYNC_CLIENT_LOOP != loop_id or _ASYNC_CLIENT.is_closed:
        _ASYNC_CLIENT = httpx.AsyncClient(headers=HEADERS)
        _ASYNC_CLIENT_LOOP = loop_id
    return _ASYNC_CLIENT


async def close_async_maps_session() -> None:
    global _ASYNC_CLIENT, _ASYNC_CLIENT_LOOP
    if _ASYNC_CLIENT is not None and not _ASYNC_CLIENT.is_closed:
        try:
            await _ASYNC_CLIENT.aclose()
        except Exception:
            pass
    _ASYNC_CLIENT = None
    _ASYNC_CLIENT_LOOP = None


def _get_http_session() -> requests.Session:
    global _HTTP_SESSION
    if _HTTP_SESSION is None:
        _HTTP_SESSION = requests.Session()
        _HTTP_SESSION.headers.update(HEADERS)
    return _HTTP_SESSION


def close_maps_session():
    global _HTTP_SESSION
    if _HTTP_SESSION is not None:
        _HTTP_SESSION.close()
        _HTTP_SESSION = None


def clear_maps_cache():
    global _last_nominatim_call
    with _OSM_LOCK:
        _MAPS_CACHE.clear()
        _last_nominatim_call = 0.0


def _cache_get(key: tuple):
    with _OSM_LOCK:
        entry = _MAPS_CACHE.get(key)
        if not entry:
            return None
        expires_at, value = entry
        if time.monotonic() > expires_at:
            _MAPS_CACHE.pop(key, None)
            return None
        return value


def _cache_set(key: tuple, value: object):
    with _OSM_LOCK:
        if len(_MAPS_CACHE) >= _MAX_CACHE_ENTRIES:
            oldest = next(iter(_MAPS_CACHE))
            _MAPS_CACHE.pop(oldest, None)
        _MAPS_CACHE[key] = (time.monotonic() + _CACHE_TTL, value)


def _respect_nominatim_rate_limit():
    global _last_nominatim_call
    with _OSM_LOCK:
        elapsed = time.monotonic() - _last_nominatim_call
        if _last_nominatim_call > 0 and elapsed < _NOMINATIM_MIN_INTERVAL:
            time.sleep(_NOMINATIM_MIN_INTERVAL - elapsed)
        _last_nominatim_call = time.monotonic()


async def _arespect_nominatim_rate_limit():
    global _last_nominatim_call
    async with _get_async_lock():
        elapsed = time.monotonic() - _last_nominatim_call
        if _last_nominatim_call > 0 and elapsed < _NOMINATIM_MIN_INTERVAL:
            await asyncio.sleep(_NOMINATIM_MIN_INTERVAL - elapsed)
        _last_nominatim_call = time.monotonic()


def _parse_coord(value: float | str, min_val: float, max_val: float) -> float | None:
    try:
        num = float(value)
    except (ValueError, TypeError):
        return None
    if not math.isfinite(num) or num < min_val or num > max_val:
        return None
    return num


def search_place(query: str) -> dict:
    norm = query.strip().lower()
    cache_key = ("search_place", norm)
    cached = _cache_get(cache_key)
    if cached is not None:
        return dict(cached)

    try:
        _respect_nominatim_rate_limit()
        if requests.get is not _ORIG_REQUESTS_GET:
            resp = requests.get(
                NOMINATIM,
                params={"q": query, "format": "json", "limit": 1},
                headers=HEADERS,
                timeout=settings.maps.nominatim_timeout,
            )
        else:
            resp = _get_http_session().get(
                NOMINATIM,
                params={"q": query, "format": "json", "limit": 1},
                headers=HEADERS,
                timeout=settings.maps.nominatim_timeout,
            )
        resp.raise_for_status()
        results = resp.json()
        if not results:
            return {"error": f"No location found for '{query}'"}
        p = results[0]
        data = {
            "name": p.get("display_name", ""),
            "latitude": p.get("lat", ""),
            "longitude": p.get("lon", ""),
            "map_url": f"{settings.maps.map_base_url}/{p['lat']}/{p['lon']}",
        }
        _cache_set(cache_key, data)
        return dict(data)
    except Exception as e:
        logger.error(f"search_place failed: {e}")
        return {"error": str(e)}


def get_nearby_places(lat: float | str, lon: float | str, category: str = "tourism") -> list:
    lat_num = _parse_coord(lat, -90.0, 90.0)
    lon_num = _parse_coord(lon, -180.0, 180.0)
    if lat_num is None or lon_num is None:
        logger.warning("get_nearby_places rejected invalid coordinates")
        return []
    if category not in ALLOWED_OVERPASS_CATEGORIES:
        logger.warning("get_nearby_places rejected unsupported category")
        return []

    cache_key = ("nearby", round(lat_num, 4), round(lon_num, 4), category)
    cached = _cache_get(cache_key)
    if cached is not None:
        return list(cached)

    radius = settings.maps.overpass_radius_m
    limit = settings.maps.overpass_limit
    timeout_s = int(settings.maps.nominatim_timeout)
    query = f'[out:json][timeout:{timeout_s}];node["{category}"](around:{radius},{lat_num},{lon_num});out {limit};'
    try:
        if requests.post is not _ORIG_REQUESTS_POST:
            resp = requests.post(OVERPASS, data=query, headers=HEADERS, timeout=settings.maps.overpass_timeout)
        else:
            resp = _get_http_session().post(OVERPASS, data=query, headers=HEADERS, timeout=settings.maps.overpass_timeout)
        resp.raise_for_status()
        elements = resp.json().get("elements", [])
        places = [
            {
                "name": e.get("tags", {}).get("name", "Unnamed"),
                "type": e.get("tags", {}).get(category, ""),
            }
            for e in elements
            if e.get("tags", {}).get("name")
        ]
        _cache_set(cache_key, places)
        return list(places)
    except Exception as e:
        logger.error(f"get_nearby_places failed: {e}")
        return []


async def asearch_place(query: str) -> dict:
    norm = query.strip().lower()
    cache_key = ("search_place", norm)
    cached = _cache_get(cache_key)
    if cached is not None:
        return dict(cached)

    try:
        await _arespect_nominatim_rate_limit()
        client = _get_async_client()
        resp = await client.get(
            NOMINATIM,
            params={"q": query, "format": "json", "limit": 1},
            headers=HEADERS,
            timeout=settings.maps.nominatim_timeout,
        )
        resp.raise_for_status()
        results = resp.json()
        if not results:
            return {"error": f"No location found for '{query}'"}
        p = results[0]
        data = {
            "name": p.get("display_name", ""),
            "latitude": p.get("lat", ""),
            "longitude": p.get("lon", ""),
            "map_url": f"{settings.maps.map_base_url}/{p['lat']}/{p['lon']}",
        }
        _cache_set(cache_key, data)
        return dict(data)
    except Exception as e:
        logger.error(f"asearch_place failed: {e}")
        return {"error": str(e)}


async def aget_nearby_places(lat: float | str, lon: float | str, category: str = "tourism") -> list:
    lat_num = _parse_coord(lat, -90.0, 90.0)
    lon_num = _parse_coord(lon, -180.0, 180.0)
    if lat_num is None or lon_num is None:
        logger.warning("aget_nearby_places rejected invalid coordinates")
        return []
    if category not in ALLOWED_OVERPASS_CATEGORIES:
        logger.warning("aget_nearby_places rejected unsupported category")
        return []

    cache_key = ("nearby", round(lat_num, 4), round(lon_num, 4), category)
    cached = _cache_get(cache_key)
    if cached is not None:
        return list(cached)

    radius = settings.maps.overpass_radius_m
    limit = settings.maps.overpass_limit
    timeout_s = int(settings.maps.nominatim_timeout)
    query = f'[out:json][timeout:{timeout_s}];node["{category}"](around:{radius},{lat_num},{lon_num});out {limit};'
    try:
        client = _get_async_client()
        resp = await client.post(
            OVERPASS,
            content=query,
            headers=HEADERS,
            timeout=settings.maps.overpass_timeout,
        )
        resp.raise_for_status()
        elements = resp.json().get("elements", [])
        places = [
            {
                "name": e.get("tags", {}).get("name", "Unnamed"),
                "type": e.get("tags", {}).get(category, ""),
            }
            for e in elements
            if e.get("tags", {}).get("name")
        ]
        _cache_set(cache_key, places)
        return list(places)
    except Exception as e:
        logger.error(f"aget_nearby_places failed: {e}")
        return []
