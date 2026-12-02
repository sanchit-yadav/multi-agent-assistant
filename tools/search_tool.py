from core.config import settings
from core.logger import logger


def search_with_status(query: str, max_results: int = 5) -> dict:
    tavily_err = ""
    try:
        from tavily import TavilyClient

        client = TavilyClient(api_key=settings.tavily_api_key)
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
