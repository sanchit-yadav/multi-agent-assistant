import math

import requests

from core.logger import logger
from core.pydantic_schemas import ALLOWED_OVERPASS_CATEGORIES

NOMINATIM = "https://nominatim.openstreetmap.org/search"
OVERPASS  = "https://overpass-api.de/api/interpreter"
HEADERS   = {"User-Agent": "EnterpriseMultiAgent/2.0"}


def _parse_coord(value: float | str, min_val: float, max_val: float) -> float | None:
    try:
        num = float(value)
    except (ValueError, TypeError):
        return None
    if not math.isfinite(num) or num < min_val or num > max_val:
        return None
    return num


def search_place(query: str) -> dict:
    try:
        resp = requests.get(
            NOMINATIM, params={"q": query, "format": "json", "limit": 1},
            headers=HEADERS, timeout=10,
        )
        results = resp.json()
        if not results:
            return {"error": f"No location found for '{query}'"}
        p = results[0]
        return {
            "name":      p.get("display_name", ""),
            "latitude":  p.get("lat", ""),
            "longitude": p.get("lon", ""),
            "map_url":   f"https://www.openstreetmap.org/#map=14/{p['lat']}/{p['lon']}",
        }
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

    query = f'[out:json];node["{category}"](around:3000,{lat_num},{lon_num});out 6;'
    try:
        resp = requests.post(OVERPASS, data=query, headers=HEADERS, timeout=15)
        elements = resp.json().get("elements", [])
        return [
            {
                "name": e.get("tags", {}).get("name", "Unnamed"),
                "type": e.get("tags", {}).get(category, ""),
            }
            for e in elements
            if e.get("tags", {}).get("name")
        ]
    except Exception as e:
        logger.error(f"get_nearby_places failed: {e}")
        return []
