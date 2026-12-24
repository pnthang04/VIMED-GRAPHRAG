from app.config import TAVILY_API_KEY
from app.services.upstream import post_json


def search_medical(query: str) -> list[dict]:
    """Search trusted medical sites; same passage columns as rag_service, empty without an API key."""
    if not TAVILY_API_KEY:
        return []
    results = post_json("https://api.tavily.com/search", TAVILY_API_KEY, {
        "query": query, "search_depth": "basic", "max_results": 5,
        "include_domains": ["who.int", "moh.gov.vn", "medlineplus.gov", "cdc.gov"],
    }, timeout=30).get("results", [])
    return [{"source": "web", "source_id": item["url"], "title": item.get("title") or item["url"],
             "source_url": item["url"], "content": item.get("content", "")} for item in results]
