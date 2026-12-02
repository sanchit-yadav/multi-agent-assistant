from core.config import settings
from core.logger import logger

_tavily_cache: tuple[type, str, object] | None = None


def search_with_status(query: str, max_results: int = 5) -> dict:
    global _tavily_cache
    tavily_err = ""
    try:
        from tavily import TavilyClient

        if _tavily_cache and _tavily_cache[0] is TavilyClient and _tavily_cache[1] == settings.tavily_api_key:
            client = _tavily_cache[2]
        else:
            client = TavilyClient(api_key=settings.tavily_api_key)
            _tavily_cache = (TavilyClient, settings.tavily_api_key, client)
        results = client.search(query=query, max_results=max_results)
        items = [
            {
                "title": r.get("title", ""),
                "url": r.get("url", ""),
                "content": r.get("content", ""),
            }
            for r in results.get("results", [])
        ]
        return {"ok": True, "provider": "tavily", "results": items, "error": ""}
    except Exception as e:
        tavily_err = str(e)
        logger.warning(f"Tavily failed: {e} — trying DuckDuckGo")

    try:
        from duckduckgo_search import DDGS

        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
        items = [
            {
                "title": r.get("title", ""),
                "url": r.get("href", ""),
                "content": r.get("body", ""),
            }
            for r in results
        ]
        return {"ok": True, "provider": "duckduckgo", "results": items, "error": ""}
    except Exception as e:
        logger.error(f"DuckDuckGo fallback failed: {e}")
        return {
            "ok": False,
            "provider": "none",
            "results": [],
            "error": f"Tavily: {tavily_err} | DuckDuckGo: {e}",
        }


def search(query: str, max_results: int = 5) -> list:
    return search_with_status(query, max_results=max_results)["results"]
