import requests
from app.config import TAVILY_API_KEY


def search_medical(query: str) -> str:
    if not TAVILY_API_KEY:
        return "Chưa cấu hình tìm kiếm web."
    response = requests.post("https://api.tavily.com/search", json={
        "query": query, "search_depth": "basic", "max_results": 5,
        "include_domains": ["who.int", "moh.gov.vn", "medlineplus.gov", "cdc.gov"],
    }, headers={"Authorization": f"Bearer {TAVILY_API_KEY}"}, timeout=30)
    response.raise_for_status()
    return "\n".join(f"{item.get('url', '')}: {item.get('content', '')}" for item in response.json().get("results", []))
