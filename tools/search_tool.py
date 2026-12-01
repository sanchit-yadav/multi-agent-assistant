from core.config import settings
from core.logger import logger


def search(query: str, max_results: int = 5) -> list:
    try:
        from tavily import TavilyClient
        client  = TavilyClient(api_key=settings.tavily_api_key)
        results = client.search(query=query, max_results=max_results)
        return [
            {
                "title":   r.get("title", ""),
                "url":     r.get("url", ""),
                "content": r.get("content", ""),
            }
            for r in results.get("results", [])
        ]
    except Exception as e:
        logger.warning(f"Tavily failed: {e} — trying DuckDuckGo")

    try:
        from duckduckgo_search import DDGS
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
        return [
            {
                "title":   r.get("title", ""),
                "url":     r.get("href", ""),
                "content": r.get("body", ""),
            }
            for r in results
        ]
    except Exception as e:
        logger.error(f"DuckDuckGo fallback failed: {e}")
        return []
