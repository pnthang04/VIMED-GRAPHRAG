"""Turn a chat message into one English search query, with a single small model call.

The articles are in English. The query also resolves follow-up questions ("Điều trị thế nào?") and Vietnamese
typed without diacritics, which the embedding model handles poorly on its own.
"""
import logging
import re
import time

from app.config import CHAT_AGENT_MODEL_NAME, OPENROUTER_API_KEY, OPENROUTER_BASE_URL
from app.services.langsmith import span
from app.services.rag_service import trace_token_usage
from app.services.upstream import UpstreamError, post_json

logger = logging.getLogger("app")

HISTORY_MESSAGES = 4
HISTORY_LENGTH = 300  # characters kept of each earlier message
QUERY_LENGTH = 300
TERM_PATTERN = re.compile(r"(?=.*[^\W\d_])[^\W_][\w /+’'().-]{0,59}")
PROMPT = """Rewrite the user's last message as one standalone English search query for a library of patient health articles.
Use earlier messages only to work out what the last one refers to. The message is usually Vietnamese, sometimes typed without diacritics.
Use the common English medical name of each condition. Put the query on the first line, at most 15 words, no quotes.
When the user names a medicine by brand, keep the brand and add its active ingredient, since the library is filed by
active ingredient. Apply this to brands sold in Vietnam as well. If unsure of the ingredient, leave it out and keep the brand.
Example: "Lipitor có tác dụng phụ gì?"
Lipitor atorvastatin side effects
When asked which diseases or conditions have, cause, or result from a symptom, risk factor, or complication (including
several symptoms), add a second line LIST: term; term with the items asked about as short English medical terms, at most 5.
LIST holds only what the user named, never your own guesses at the answer.
Also use LIST when asked what raises the risk of a condition. For other questions about one named disease, such as its
symptoms, diagnosis, treatment, diet, or vaccine, write only the first line.
Example: "Bệnh nào gây chảy máu cam và dễ bầm tím?"
conditions causing nosebleeds and easy bruising
LIST: nosebleeds; easy bruising
Example: "Viêm thanh quản điều trị thế nào?"
laryngitis treatment
If the last message is only a greeting, thanks, or a question about you, reply NONE."""


def _list_terms(line: str) -> tuple[str, ...]:
    if not line.startswith("LIST:") or len(line) > QUERY_LENGTH:
        return ()
    terms = [term.strip() for term in line[5:].split(";")]
    if len(terms) > 5 or any(not TERM_PATTERN.fullmatch(term) for term in terms):
        return ()
    return tuple({term.casefold(): term for term in terms}.values())


def search_query(workspace_id: str, message: str, history: list[dict] = (),
                 trace_id: str | None = None) -> tuple[str | None, tuple[str, ...]]:
    """Return (query, terms); the query is None for small talk or the message if the call fails."""
    earlier = "\n".join(f"{item['role']}: {item['content'][:HISTORY_LENGTH]}" for item in history[-HISTORY_MESSAGES:])
    content = f"Earlier messages:\n{earlier}\n\nLast message:\n{message}" if earlier else message
    started = time.perf_counter()
    with span("rewrite", inputs={"message": content}) as run:
        try:
            payload = post_json(f"{OPENROUTER_BASE_URL}/chat/completions", OPENROUTER_API_KEY, {
                "model": CHAT_AGENT_MODEL_NAME, "temperature": 0, "max_tokens": 96, "reasoning": {"enabled": False},
                "provider": {"sort": "latency"},
                "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": content}],
            }, timeout=10)
            lines = payload["choices"][0]["message"]["content"].strip().splitlines()
        except (UpstreamError, LookupError, TypeError, AttributeError) as exc:
            logger.warning("Không viết lại được câu hỏi (%s)", type(exc).__name__)
            return message, ()
        query = lines[0].strip().strip('"')[:QUERY_LENGTH] if lines else ""
        query = " ".join(query.split()[:15])
        terms = _list_terms(lines[1].strip()) if len(lines) == 2 and query else ()
        if run:
            run.end(outputs={"query": query})
    trace_token_usage(workspace_id, "rewrite", CHAT_AGENT_MODEL_NAME, payload.get("usage") or {}, trace_id=trace_id,
                      duration_ms=round((time.perf_counter() - started) * 1000))
    if query.rstrip(".").upper() == "NONE":
        return None, ()
    if not query or query.startswith("LIST:"):
        return message, ()
    return query, terms
