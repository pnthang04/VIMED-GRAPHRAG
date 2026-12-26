import logging
import time
from collections import defaultdict

from psycopg.errors import UndefinedColumn, UndefinedFunction, UndefinedTable

from app.config import (
    EMBEDDING_DIMENSIONS,
    EMBEDDING_MODEL_NAME,
    OPENROUTER_API_KEY,
    OPENROUTER_BASE_URL,
    RERANK_MODEL_NAME,
    settings,
)
from app.database.postgres import connect, execute, fetch_all
from app.services.langsmith import span
from app.services.upstream import post_json

logger = logging.getLogger("app")

RRF_K = 60
CANDIDATE_LIMIT = 30  # per search
HNSW_EF_SEARCH = 400  # the default, 40, missed the nearest passages of some questions once the library reached 24,000
DENSE_CHUNK_SCAN_LIMIT = 200  # overfetch before capping articles, below HNSW_EF_SEARCH
ARTICLE_LIMIT = 3  # keep long articles from crowding out other matches
RERANK_LIMIT = 30  # the reranker is the most expensive call of a question, so it only reads the best candidates
CONTEXT_LIMIT = 6
GRAPH_NODES = 10  # entities nearest to the question
GRAPH_EDGES = 50  # their facts; the articles of these facts become candidates
GRAPH_PASSAGES = 3  # passages of those articles that the reranker reads on top of RERANK_LIMIT
GRAPH_FACTS = 8  # facts written into the prompt
EVIDENCE_LENGTH = 300  # characters of evidence per fact
TERM_NODES = 12  # names close to a term; the same name can exist once per type
TERM_SIMILARITY = 0.90  # lower values mix up symptoms: "loss of smell" is 0.83 from "loss of appetite"
REVERSE_FACTS = 20  # diseases listed for "which diseases cause ..."
TOTAL_GRAPH_FACTS = 30
REVERSE_EVIDENCE_LENGTH = 160
ADVICE_PATTERN = r"\m(avoid|avoiding|quit|quitting|stop)\M"  # "avoid smoke" is advice, not proof that smoke causes the disease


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
    payload = post_json(f"{OPENROUTER_BASE_URL}/embeddings", OPENROUTER_API_KEY, {
        "model": EMBEDDING_MODEL_NAME,
        "input": texts,
        "input_type": input_type,
        "dimensions": EMBEDDING_DIMENSIONS,
        "encoding_format": "float",
        "provider": {"sort": "latency"},  # one of OpenRouter's providers often took 20-30 s for a single question
    })
    duration_ms = round((time.perf_counter() - started) * 1000)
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


# Every candidate has the same columns, so passages can be fused, reranked and cited the same way.
FAQ_COLUMNS = """'faq' AS source, id AS source_id, 0 AS position, question AS title, NULL AS source_url,
                  'FAQ: ' || question || E'\nTrả lời: ' || answer AS content"""
CHUNK_COLUMNS = """'knowledge' AS source, c.knowledge_id AS source_id, c.position, k.title, k.source_url, c.content"""
CHUNK_TABLES = """knowledge_chunks c JOIN knowledge k
                  ON k.workspace_id = c.workspace_id AND k.id = c.knowledge_id"""


def _vector_search(query: str, params) -> list[dict]:
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute("SET LOCAL hnsw.iterative_scan = strict_order")
        cursor.execute(f"SET LOCAL hnsw.ef_search = {HNSW_EF_SEARCH}")
        cursor.execute(query, params)
        return cursor.fetchall()


def _best(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda item: item["score"], reverse=True)[:CANDIDATE_LIMIT]


def _dense_faqs(workspace_id: str, query_vector: str) -> list[dict]:
    return _vector_search(
        f"""SELECT {FAQ_COLUMNS}, 1 - (embedding <=> %(vector)s::halfvec) AS score
           FROM faqs WHERE workspace_id = %(workspace)s AND embedding IS NOT NULL
           ORDER BY embedding <=> %(vector)s::halfvec LIMIT %(limit)s""",
        {"vector": query_vector, "workspace": workspace_id, "limit": CANDIDATE_LIMIT},
    )


def _dense_chunks(workspace_id: str, query_vector: str, articles: list[str] | None = None) -> list[dict]:
    """Nearest chunks capped per article, restricted to the given articles when provided."""
    only = "AND c.knowledge_id = ANY(%(articles)s)" if articles else ""
    return _vector_search(
        f"""WITH nearest AS (
               SELECT c.knowledge_id, c.position, c.embedding <=> %(vector)s::halfvec AS distance
               FROM knowledge_chunks c
               WHERE c.workspace_id = %(workspace)s AND c.embedding IS NOT NULL {only}
               ORDER BY c.embedding <=> %(vector)s::halfvec LIMIT %(scan_limit)s
           ), kept AS (
               SELECT knowledge_id, position, distance
               FROM (
                   SELECT knowledge_id, position, distance,
                          row_number() OVER (PARTITION BY knowledge_id ORDER BY distance) AS article_rank
                   FROM nearest
               ) ranked
               WHERE article_rank <= %(article_limit)s
               ORDER BY distance LIMIT %(limit)s
           )
           SELECT {CHUNK_COLUMNS}, 1 - kept.distance AS score
           FROM {CHUNK_TABLES}
           JOIN kept ON kept.knowledge_id = c.knowledge_id AND kept.position = c.position
           WHERE c.workspace_id = %(workspace)s
           ORDER BY kept.distance""",
        {"vector": query_vector, "workspace": workspace_id, "articles": articles,
         "scan_limit": DENSE_CHUNK_SCAN_LIMIT, "article_limit": ARTICLE_LIMIT, "limit": CANDIDATE_LIMIT},
    )


def _sparse_faqs(workspace_id: str, query: str) -> list[dict]:
    return fetch_all(
        f"""SELECT {FAQ_COLUMNS},
                  ts_rank_cd(to_tsvector('simple', question || ' ' || answer), plainto_tsquery('simple', %s)) AS score
           FROM faqs
           WHERE workspace_id = %s AND to_tsvector('simple', question || ' ' || answer) @@ plainto_tsquery('simple', %s)
           ORDER BY score DESC LIMIT %s""",
        (query, workspace_id, query, CANDIDATE_LIMIT),
    )


def _sparse_chunks(workspace_id: str, query: str) -> list[dict]:
    return fetch_all(
        f"""SELECT {CHUNK_COLUMNS},
                  ts_rank_cd(to_tsvector('simple', c.content), plainto_tsquery('simple', %s)) AS score
           FROM {CHUNK_TABLES}
           WHERE c.workspace_id = %s AND to_tsvector('simple', c.content) @@ plainto_tsquery('simple', %s)
           ORDER BY score DESC LIMIT %s""",
        (query, workspace_id, query, CANDIDATE_LIMIT),
    )


def _fact_key(fact: dict) -> tuple:
    return fact["src"], fact["relation"], fact["dst"]


def _graph_edges(workspace_id: str, query_vector: str) -> list[dict]:
    """Facts one hop from the entities nearest to the question, best first.

    The graph has no workspace column. A fact is visible only in a workspace that holds the article
    it was extracted from. Returns nothing when the graph was never loaded, or before migration 003 converts it.
    """
    try:
        rows = _vector_search(
            """WITH nodes AS MATERIALIZED (
                   SELECT id FROM graph_nodes WHERE embedding IS NOT NULL
                   ORDER BY embedding <=> %(vector)s::halfvec LIMIT %(nodes)s
               )
               SELECT s.name AS src, e.relation, d.name AS dst, left(e.evidence_text, %(evidence)s) AS evidence,
                      'knowledge' AS source, k.id AS source_id, k.title, k.source_url
               FROM graph_edges e
               JOIN knowledge k ON k.workspace_id = %(workspace)s AND k.id = e.doc_id
               JOIN graph_nodes s ON s.id = e.src
               JOIN graph_nodes d ON d.id = e.dst
               WHERE e.src IN (SELECT id FROM nodes) OR e.dst IN (SELECT id FROM nodes)
               ORDER BY (s.embedding <=> %(vector)s::halfvec) + (d.embedding <=> %(vector)s::halfvec), e.id
               LIMIT %(edges)s""",
            {"vector": query_vector, "workspace": workspace_id, "nodes": GRAPH_NODES,
             "evidence": EVIDENCE_LENGTH, "edges": GRAPH_EDGES},
        )
    except (UndefinedTable, UndefinedColumn, UndefinedFunction):
        return []
    unique = {}  # several articles can state the same fact
    for row in rows:
        unique.setdefault(_fact_key(row), row)
    return list(unique.values())


def _reverse_facts(workspace_id: str, term_vectors: list[str]) -> list[dict]:
    try:
        rows = _vector_search(
            """WITH matched AS MATERIALIZED (
                   SELECT t.term, nearest.id, 1 - nearest.distance AS similarity
                   FROM unnest(%(vectors)s::text[]) WITH ORDINALITY AS t(embedding, term)
                   CROSS JOIN LATERAL (
                       SELECT n.id, n.embedding <=> t.embedding::halfvec AS distance
                       FROM graph_nodes n WHERE n.embedding IS NOT NULL
                       ORDER BY n.embedding <=> t.embedding::halfvec LIMIT %(nodes)s
                   ) nearest
                   WHERE 1 - nearest.distance >= %(similarity)s
               )
               SELECT m.term, m.similarity, CASE WHEN e.dst = m.id THEN s.name ELSE d.name END AS answer,
                      s.name AS src, e.relation, d.name AS dst, left(e.evidence_text, %(evidence)s) AS evidence,
                      'knowledge' AS source, k.id AS source_id, k.title, k.source_url
               FROM matched m
               JOIN graph_edges e ON
                   (e.dst = m.id AND e.relation IN ('has_symptom', 'has_risk_factor', 'has_complication'))
                   OR (e.src = m.id AND e.relation = 'has_risk_factor')
               JOIN knowledge k ON k.workspace_id = %(workspace)s AND k.id = e.doc_id
               JOIN graph_nodes s ON s.id = e.src
               JOIN graph_nodes d ON d.id = e.dst
               WHERE (CASE WHEN e.dst = m.id THEN e.src ELSE e.dst END) NOT IN (SELECT id FROM matched)
                 AND NOT (e.relation = 'has_risk_factor' AND e.evidence_text ~* %(advice)s)
               ORDER BY m.similarity DESC, e.id, m.term""",
            {"vectors": term_vectors, "workspace": workspace_id, "nodes": TERM_NODES,
             "similarity": TERM_SIMILARITY, "evidence": REVERSE_EVIDENCE_LENGTH, "advice": ADVICE_PATTERN},
        )
    except (UndefinedTable, UndefinedColumn, UndefinedFunction):
        return []

    matches, articles = defaultdict(dict), defaultdict(set)
    for row in rows:
        name = row["answer"]
        matches[name].setdefault(row["term"], row)  # the strongest match comes first
        articles[name].add(row["source_id"])
    ranked = sorted(matches, key=lambda name: (
        -len(matches[name]), -len(articles[name]), -max(row["similarity"] for row in matches[name].values()), name))
    facts = [row for name in ranked[:REVERSE_FACTS] for row in matches[name].values()][:TOTAL_GRAPH_FACTS]
    return [{key: value for key, value in row.items() if key not in ("term", "similarity", "answer")}
            | {"reverse": True} for row in facts]


def _passage(document: dict) -> tuple:
    return document["source"], document["source_id"], document["position"]


def reciprocal_rank_fusion(*rankings: list[dict]) -> list[dict]:
    scores = defaultdict(float)
    documents = {}
    for ranking in rankings:
        for rank, document in enumerate(ranking, 1):
            key = _passage(document)
            documents[key] = document
            scores[key] += 1 / (RRF_K + rank)
    return [documents[key] for key in sorted(scores, key=scores.get, reverse=True)]


def rerank(workspace_id: str, query: str, candidates: list[dict], trace_id: str | None = None,
           limit: int = CONTEXT_LIMIT) -> list[dict]:
    if not candidates:
        return []
    started = time.perf_counter()
    payload = post_json(f"{OPENROUTER_BASE_URL}/rerank", OPENROUTER_API_KEY, {
        "model": RERANK_MODEL_NAME,
        "query": query,
        "documents": [item["content"] for item in candidates],
        "top_n": min(limit, len(candidates)),
    })
    duration_ms = round((time.perf_counter() - started) * 1000)
    _trace_usage(workspace_id, "rerank", RERANK_MODEL_NAME, payload, trace_id, duration_ms)
    return [candidates[item["index"]] | {"rerank_score": item["relevance_score"]} for item in payload["results"]]


def retrieve(workspace_id: str, query: str, route: str = "hybrid", trace_id: str | None = None,
             graph: bool | None = None, limit: int = CONTEXT_LIMIT,
             search: str | None = None, terms: tuple[str, ...] = ()) -> tuple[list[dict], list[dict]]:
    """Return (passages, graph facts) for a question, using one embedding call and one rerank call.

    search is the question rewritten for the articles. The full-text search keeps the original words, which match
    Vietnamese documents and FAQs.
    """
    with span("retrieve", "retriever", {"query": query, "search": search, "route": route}) as run:
        passages, facts = _retrieve(workspace_id, query, search or query, route, trace_id, graph, limit, terms)
        if run:
            run.end(outputs={"documents": [
                {"type": "Document", "page_content": item["content"],
                 "metadata": {key: item[key] for key in ("source_id", "title", "source_url", "rerank_score")}}
                for item in passages], "facts": [f"{fact['src']} | {fact['relation']} | {fact['dst']}" for fact in facts]})
    return passages, facts


def _retrieve(workspace_id, query, search, route, trace_id, graph, limit, terms):
    graph_enabled = route != "faq" and (settings.GRAPH_ENABLED if graph is None else graph)
    query_vector, *term_vectors = map(vector_literal, embed_texts(
        workspace_id, [search, *(terms if graph_enabled else ())], "search_query", trace_id))
    dense, sparse, linked, facts = [], [], [], []
    if route != "knowledge":
        dense += _dense_faqs(workspace_id, query_vector)
        sparse += _sparse_faqs(workspace_id, query)
    if route != "faq":
        dense += _dense_chunks(workspace_id, query_vector)
        sparse += _sparse_chunks(workspace_id, query)
        if graph_enabled:
            edges = _graph_edges(workspace_id, query_vector)
            reverse = _reverse_facts(workspace_id, term_vectors) if term_vectors else []
            seen = {_fact_key(fact) for fact in reverse}
            nearest = [fact for fact in edges if _fact_key(fact) not in seen][:GRAPH_FACTS]
            facts = (reverse + nearest)[:TOTAL_GRAPH_FACTS]
            if edges:
                linked = _dense_chunks(workspace_id, query_vector, list({edge["source_id"] for edge in edges}))
    candidates = reciprocal_rank_fusion(_best(dense), _best(sparse))[:max(RERANK_LIMIT, limit)]
    # The graph only adds passages. Fused as a third ranking, it pushed passages that held the answer out of the list.
    found = {_passage(item) for item in candidates}
    added = [item for item in linked if _passage(item) not in found][:GRAPH_PASSAGES]
    candidates += added
    with span("rerank", inputs={"candidates": [item["title"] for item in candidates], "from_graph": len(added)}) as run:
        passages = rerank(workspace_id, search, candidates, trace_id, limit)
        if run:
            run.end(outputs={"kept": [item["title"] for item in passages]})
    return passages, facts
