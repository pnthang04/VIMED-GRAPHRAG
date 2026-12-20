import logging
import time
from collections import defaultdict

import requests

from app.config import (
    EMBEDDING_DIMENSIONS,
    EMBEDDING_MODEL_NAME,
    OPENROUTER_API_KEY,
    OPENROUTER_BASE_URL,
    RERANK_MODEL_NAME,
)
from app.database.postgres import connect, execute, fetch_all

logger = logging.getLogger("app")

RRF_K = 60
CANDIDATE_LIMIT = 20
CONTEXT_LIMIT = 6


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {OPENROUTER_API_KEY}", "Content-Type": "application/json"}


def _trace_usage(
    workspace_id: str,
    operation: str,
    model: str,
    response: dict,
    trace_id: str | None = None,
    duration_ms: int = 0,
    provider: str = "openrouter",
) -> None:
    usage = response.get("usage") or {}
    try:
        execute(
            """INSERT INTO ai_usage
               (workspace_id, operation, provider, model, request_id, trace_id, prompt_tokens, total_tokens, cached_tokens, search_units, cost_usd, duration_ms)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                workspace_id,
                operation,
                provider,
                model,
                response.get("id"),
                trace_id,
                usage.get("prompt_tokens", 0),
                usage.get("total_tokens", 0),
                usage.get("cached_tokens", 0),
                usage.get("search_units", 0),
                usage.get("cost", 0),
                duration_ms,
            ),
        )
    except Exception:
        logger.warning("Không thể ghi thông tin sử dụng mô hình")


def trace_token_usage(
    workspace_id: str,
    operation: str,
    model: str,
    usage: dict,
    request_id: str | None = None,
    trace_id: str | None = None,
    duration_ms: int = 0,
) -> None:
    _trace_usage(workspace_id, operation, model, {"id": request_id, "usage": usage}, trace_id, duration_ms)


def trace_request_duration(workspace_id: str, operation: str, trace_id: str | None, duration_ms: int) -> None:
    """Ghi wall-clock time của toàn bộ request (không gắn với 1 model cụ thể)."""
    _trace_usage(workspace_id, operation, "-", {}, trace_id, duration_ms)


def trace_tool_usage(
    workspace_id: str,
    operation: str,
    provider: str,
    model: str,
    search_units: int,
    duration_ms: int,
    trace_id: str | None = None,
) -> None:
    """Ghi usage của external tool (vd. Tavily) không đi qua OpenRouter."""
    _trace_usage(
        workspace_id, operation, model, {"usage": {"search_units": search_units}}, trace_id, duration_ms, provider=provider
    )


def embed_texts(workspace_id: str, texts: list[str], input_type: str, trace_id: str | None = None) -> list[list[float]]:
    if not texts:
        return []
    started = time.perf_counter()
    response = requests.post(
        f"{OPENROUTER_BASE_URL}/embeddings",
        headers=_headers(),
        json={
            "model": EMBEDDING_MODEL_NAME,
            "input": texts,
            "input_type": input_type,
            "dimensions": EMBEDDING_DIMENSIONS,
            "encoding_format": "float",
        },
        timeout=60,
    )
    duration_ms = round((time.perf_counter() - started) * 1000)
    response.raise_for_status()
    payload = response.json()
    _trace_usage(workspace_id, f"embedding_{input_type}", EMBEDDING_MODEL_NAME, payload, trace_id, duration_ms)
    rows = sorted(payload["data"], key=lambda item: item["index"])
    embeddings = [item["embedding"] for item in rows]
    if len(embeddings) != len(texts) or any(len(value) != EMBEDDING_DIMENSIONS for value in embeddings):
        raise ValueError("Embedding response không đúng số lượng hoặc kích thước")
    return embeddings


def vector_literal(embedding: list[float]) -> str:
    return "[" + ",".join(str(value) for value in embedding) + "]"


def embed_faq(workspace_id: str, question: str, answer: str) -> str:
    embedding = embed_texts(workspace_id, [f"Câu hỏi: {question}\nTrả lời: {answer}"], "search_document")[0]
    return vector_literal(embedding)


def _vector_search(query: str, params: tuple) -> list[dict]:
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute("SET LOCAL hnsw.iterative_scan = strict_order")
        cursor.execute(query, params)
        return cursor.fetchall()


def _dense_candidates(workspace_id: str, query_vector: str) -> list[dict]:
    faqs = _vector_search(
        """SELECT 'faq' AS source, id AS source_id, 0 AS position,
                  'FAQ: ' || question || E'\nTrả lời: ' || answer AS content,
                  1 - (embedding <=> %s::vector) AS score
           FROM faqs WHERE workspace_id = %s AND embedding IS NOT NULL
           ORDER BY embedding <=> %s::vector LIMIT %s""",
        (query_vector, workspace_id, query_vector, CANDIDATE_LIMIT),
    )
    chunks = _vector_search(
        """SELECT 'knowledge' AS source, knowledge_id AS source_id, position, content,
                  1 - (embedding <=> %s::vector) AS score
           FROM knowledge_chunks WHERE workspace_id = %s AND embedding IS NOT NULL
           ORDER BY embedding <=> %s::vector LIMIT %s""",
        (query_vector, workspace_id, query_vector, CANDIDATE_LIMIT),
    )
    return sorted(faqs + chunks, key=lambda item: item["score"], reverse=True)[:CANDIDATE_LIMIT]


def _dense_faq_candidates(workspace_id: str, query_vector: str) -> list[dict]:
    return _vector_search(
        """SELECT 'faq' AS source, id AS source_id, 0 AS position,
                  'FAQ: ' || question || E'\nTrả lời: ' || answer AS content,
                  1 - (embedding <=> %s::vector) AS score
           FROM faqs WHERE workspace_id = %s AND embedding IS NOT NULL
           ORDER BY embedding <=> %s::vector LIMIT %s""",
        (query_vector, workspace_id, query_vector, CANDIDATE_LIMIT),
    )


def _dense_knowledge_candidates(workspace_id: str, query_vector: str) -> list[dict]:
    return _vector_search(
        """SELECT 'knowledge' AS source, knowledge_id AS source_id, position, content,
                  1 - (embedding <=> %s::vector) AS score
           FROM knowledge_chunks WHERE workspace_id = %s AND embedding IS NOT NULL
           ORDER BY embedding <=> %s::vector LIMIT %s""",
        (query_vector, workspace_id, query_vector, CANDIDATE_LIMIT),
    )


def _sparse_candidates(workspace_id: str, query: str) -> list[dict]:
    faqs = fetch_all(
        """SELECT 'faq' AS source, id AS source_id, 0 AS position,
                  'FAQ: ' || question || E'\nTrả lời: ' || answer AS content,
                  ts_rank_cd(to_tsvector('simple', question || ' ' || answer), plainto_tsquery('simple', %s)) AS score
           FROM faqs
           WHERE workspace_id = %s AND to_tsvector('simple', question || ' ' || answer) @@ plainto_tsquery('simple', %s)
           ORDER BY score DESC LIMIT %s""",
        (query, workspace_id, query, CANDIDATE_LIMIT),
    )
    chunks = fetch_all(
        """SELECT 'knowledge' AS source, knowledge_id AS source_id, position, content,
                  ts_rank_cd(to_tsvector('simple', content), plainto_tsquery('simple', %s)) AS score
           FROM knowledge_chunks
           WHERE workspace_id = %s AND to_tsvector('simple', content) @@ plainto_tsquery('simple', %s)
           ORDER BY score DESC LIMIT %s""",
        (query, workspace_id, query, CANDIDATE_LIMIT),
    )
    return sorted(faqs + chunks, key=lambda item: item["score"], reverse=True)[:CANDIDATE_LIMIT]


def _sparse_faq_candidates(workspace_id: str, query: str) -> list[dict]:
    return fetch_all(
        """SELECT 'faq' AS source, id AS source_id, 0 AS position,
                  'FAQ: ' || question || E'\nTrả lời: ' || answer AS content,
                  ts_rank_cd(to_tsvector('simple', question || ' ' || answer), plainto_tsquery('simple', %s)) AS score
           FROM faqs
           WHERE workspace_id = %s AND to_tsvector('simple', question || ' ' || answer) @@ plainto_tsquery('simple', %s)
           ORDER BY score DESC LIMIT %s""",
        (query, workspace_id, query, CANDIDATE_LIMIT),
    )


def _sparse_knowledge_candidates(workspace_id: str, query: str) -> list[dict]:
    return fetch_all(
        """SELECT 'knowledge' AS source, knowledge_id AS source_id, position, content,
                  ts_rank_cd(to_tsvector('simple', content), plainto_tsquery('simple', %s)) AS score
           FROM knowledge_chunks
           WHERE workspace_id = %s AND to_tsvector('simple', content) @@ plainto_tsquery('simple', %s)
           ORDER BY score DESC LIMIT %s""",
        (query, workspace_id, query, CANDIDATE_LIMIT),
    )


def reciprocal_rank_fusion(*rankings: list[dict]) -> list[dict]:
    scores = defaultdict(float)
    documents = {}
    for ranking in rankings:
        for rank, document in enumerate(ranking, 1):
            key = (document["source"], document["source_id"], document["position"])
            documents[key] = document
            scores[key] += 1 / (RRF_K + rank)
    return [documents[key] for key in sorted(scores, key=scores.get, reverse=True)]


def rerank(workspace_id: str, query: str, candidates: list[dict], trace_id: str | None = None) -> list[dict]:
    if not candidates:
        return []
    started = time.perf_counter()
    response = requests.post(
        f"{OPENROUTER_BASE_URL}/rerank",
        headers=_headers(),
        json={
            "model": RERANK_MODEL_NAME,
            "query": query,
            "documents": [item["content"] for item in candidates],
            "top_n": min(CONTEXT_LIMIT, len(candidates)),
        },
        timeout=60,
    )
    duration_ms = round((time.perf_counter() - started) * 1000)
    response.raise_for_status()
    payload = response.json()
    _trace_usage(workspace_id, "rerank", RERANK_MODEL_NAME, payload, trace_id, duration_ms)
    return [candidates[item["index"]] | {"rerank_score": item["relevance_score"]} for item in payload["results"]]


def hybrid_retrieve(workspace_id: str, query: str, trace_id: str | None = None) -> list[dict]:
    query_vector = vector_literal(embed_texts(workspace_id, [query], "search_query", trace_id)[0])
    fused = reciprocal_rank_fusion(
        _dense_candidates(workspace_id, query_vector),
        _sparse_candidates(workspace_id, query),
    )[:CANDIDATE_LIMIT]
    return rerank(workspace_id, query, fused, trace_id)


def faq_retrieve(workspace_id: str, query: str, trace_id: str | None = None) -> list[dict]:
    query_vector = vector_literal(embed_texts(workspace_id, [query], "search_query", trace_id)[0])
    fused = reciprocal_rank_fusion(
        _dense_faq_candidates(workspace_id, query_vector),
        _sparse_faq_candidates(workspace_id, query),
    )[:CANDIDATE_LIMIT]
    return rerank(workspace_id, query, fused, trace_id)


def knowledge_retrieve(workspace_id: str, query: str, trace_id: str | None = None) -> list[dict]:
    query_vector = vector_literal(embed_texts(workspace_id, [query], "search_query", trace_id)[0])
    fused = reciprocal_rank_fusion(
        _dense_knowledge_candidates(workspace_id, query_vector),
        _sparse_knowledge_candidates(workspace_id, query),
    )[:CANDIDATE_LIMIT]
    return rerank(workspace_id, query, fused, trace_id)
