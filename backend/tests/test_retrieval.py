import pytest

from app.services import rag_service


def passages(name, count):
    return [{"source": "knowledge", "source_id": name, "position": n, "title": name, "source_url": None,
             "content": f"{name} {n}", "score": 1 - n / 100} for n in range(count)]


def test_graph_adds_passages_and_never_replaces_one(monkeypatch):
    """Fused as a third ranking, the graph once pushed the passage that held the answer out of the list."""
    count = rag_service.RERANK_LIMIT + 1
    near, linked, reranked = passages("near", count), passages("linked", 20), []
    monkeypatch.setattr(rag_service, "CANDIDATE_LIMIT", count)  # exercise the rerank cutoff independently
    monkeypatch.setattr(rag_service, "embed_texts", lambda *args: [[1.0]])
    monkeypatch.setattr(rag_service, "_sparse_chunks", lambda *args: [])
    monkeypatch.setattr(rag_service, "_graph_edges", lambda *args: [
        {"source_id": "linked", "src": "a", "relation": "causes", "dst": "b"}])
    # the graph also finds the best passage of the plain search, which must not be read twice
    monkeypatch.setattr(rag_service, "_dense_chunks",
                        lambda workspace, vector, articles=None: [near[0], *linked] if articles else near)
    monkeypatch.setattr(rag_service, "rerank", lambda workspace, query, candidates, *args: reranked.append(candidates) or [])
    for graph in (False, True):
        rag_service.retrieve("w1", "question", "knowledge", graph=graph)
    plain, with_graph = reranked
    assert plain == near[:rag_service.RERANK_LIMIT]
    assert with_graph == plain + linked[:rag_service.GRAPH_PASSAGES]


@pytest.mark.parametrize("count", [1, 30])
def test_reverse_facts_precede_unique_nearest_facts(monkeypatch, count):
    def fact(index):
        return {"src": f"condition-{index}", "relation": "has_symptom", "dst": "sweating", "source_id": "article"}

    batches = []
    reverse = [fact(index) | {"reverse": True} for index in range(count)]
    nearest = [fact(0), *(fact(index) for index in range(count, count + 10))]
    monkeypatch.setattr(rag_service, "embed_texts", lambda w, texts, *args: batches.append(texts) or [[1]] * len(texts))
    monkeypatch.setattr(rag_service, "_sparse_chunks", lambda *args: [])
    monkeypatch.setattr(rag_service, "_dense_chunks", lambda *args: [])
    monkeypatch.setattr(rag_service, "_graph_edges", lambda *args: nearest)
    monkeypatch.setattr(rag_service, "_reverse_facts", lambda *args: reverse)

    assert rag_service.retrieve("w1", "question", "knowledge", graph=False, terms=("sweating",)) == ([], [])
    assert rag_service.retrieve("w1", "question", "knowledge", graph=True, terms=("sweating",)) == (
        [], (reverse + nearest[1:9])[:30])
    assert batches == [["question"], ["question", "sweating"]]


def test_reverse_facts_count_distinct_articles_and_keep_best_fact_per_term(monkeypatch):
    rows = [
        ("most terms", 1, "a", 1.0),
        ("one article", 1, "a", 1.0),
        ("two articles", 1, "a", 0.99),
        ("two articles", 1, "b", 0.90),
        ("one article", 1, "a", 0.90),
        ("most terms", 2, "a", 0.80),
        *((f"other {index:02}", 1, "a", 0.75) for index in reversed(range(21))),
    ]
    rows = [{"answer": name, "term": term, "source_id": article, "similarity": score, "src": name}
            for name, term, article, score in rows]
    monkeypatch.setattr(rag_service, "_vector_search", lambda *args: rows)
    facts = rag_service._reverse_facts("w1", ["[1]", "[2]"])
    assert [(fact["src"], fact["source_id"]) for fact in facts[:4]] == [
        ("most terms", "a"), ("most terms", "a"), ("two articles", "a"), ("one article", "a")]
    assert [fact["src"] for fact in facts[4:]] == [f"other {index:02}" for index in range(17)]
    assert all(fact["reverse"] for fact in facts)
