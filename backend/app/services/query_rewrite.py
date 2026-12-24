"""Turn a chat message into one English search query, with a single small model call.

The articles are in English. The query also resolves follow-up questions ("Điều trị thế nào?") and Vietnamese
typed without diacritics, which the embedding model handles poorly on its own.
"""
import logging
import time

from app.config import CHAT_AGENT_MODEL_NAME, OPENROUTER_API_KEY, OPENROUTER_BASE_URL
from app.services.langsmith import span
from app.services.rag_service import trace_token_usage
from app.services.upstream import UpstreamError, post_json

logger = logging.getLogger("app")

HISTORY_MESSAGES = 4
HISTORY_LENGTH = 300  # characters kept of each earlier message
QUERY_LENGTH = 300
PROMPT = """Rewrite the user's last message as one standalone English search query for a library of patient health articles.
Use earlier messages only to work out what the last one refers to. The message is usually Vietnamese, sometimes typed without diacritics.
Use the common English medical name of each condition. Reply with the query only, at most 15 words, no quotes.
If the last message is only a greeting, thanks, or a question about you, reply NONE."""


def search_query(workspace_id: str, message: str, history: list[dict] = (), trace_id: str | None = None) -> str | None:
    """Return the query, None when nothing needs to be looked up, or the message itself if the call fails."""
    earlier = "\n".join(f"{item['role']}: {item['content'][:HISTORY_LENGTH]}" for item in history[-HISTORY_MESSAGES:])
    content = f"Earlier messages:\n{earlier}\n\nLast message:\n{message}" if earlier else message
    started = time.perf_counter()
    with span("rewrite", inputs={"message": content}) as run:
        try:
            payload = post_json(f"{OPENROUTER_BASE_URL}/chat/completions", OPENROUTER_API_KEY, {
                "model": CHAT_AGENT_MODEL_NAME, "temperature": 0, "max_tokens": 60, "reasoning": {"enabled": False},
                "provider": {"sort": "latency"},
                "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": content}],
            }, timeout=10)
            query = payload["choices"][0]["message"]["content"].strip().strip('"')[:QUERY_LENGTH]
        except (UpstreamError, LookupError, TypeError, AttributeError) as exc:
            logger.warning("Không viết lại được câu hỏi (%s)", type(exc).__name__)
            return message
        if run:
            run.end(outputs={"query": query})
    trace_token_usage(workspace_id, "rewrite", CHAT_AGENT_MODEL_NAME, payload.get("usage") or {}, trace_id=trace_id,
                      duration_ms=round((time.perf_counter() - started) * 1000))
    return None if query.rstrip(".").upper() == "NONE" else query or message
