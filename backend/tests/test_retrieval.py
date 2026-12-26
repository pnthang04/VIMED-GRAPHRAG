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
