"""Integration against a disposable, real PostgreSQL/pgvector service."""
import json
import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

from app.config import settings
from app.database import postgres
from app.main import app
from app.services import rag_service, upstream

pytestmark = pytest.mark.integration
MIGRATIONS = sorted((Path(__file__).parents[2] / "graph" / "migrations").glob("*.sql"))


def vector(x, y):
    return "[" + ",".join(map(str, [x, y] + [0] * 1534)) + "]"


@pytest.fixture
def client(monkeypatch):
    """The app on an empty schema of the test database."""
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    schema = f"test_{uuid4().hex}"
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        monkeypatch.setattr(postgres, "DATABASE_URL", make_conninfo(url, options=f"-c search_path={schema},public"))
        monkeypatch.setattr(postgres, "_initialized", False)
        monkeypatch.setattr(postgres, "_idle", [])
        monkeypatch.setattr(settings, "API_KEY", "")
        monkeypatch.setattr(settings, "CHAT_PER_MINUTE", 0)
        try:
            yield TestClient(app)
        finally:
            for connection, _ in postgres._idle:
                connection.close()
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


@pytest.fixture
def provider(monkeypatch):
    """Fake OpenRouter; return the calls it received. Every text has the same embedding."""
    calls = []

    class Response:
        ok = True

        def __init__(self, payload):
            self.payload = payload | {"usage": {"cost": 0.001}}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def json(self):
            return self.payload

        def iter_lines(self):
            return [b"data: " + json.dumps(self.payload).encode(), b"data: [DONE]"]

    def post(url, json, **kwargs):
        calls.append((url.rsplit("/", 1)[-1], json))
        if url.endswith("/embeddings"):
            return Response({"data": [{"index": i, "embedding": [1.0] + [0.0] * 1535} for i, _ in enumerate(json["input"])]})
        if url.endswith("/rerank"):
            return Response({"results": [{"index": i, "relevance_score": 1.0} for i in range(json["top_n"])]})
        if not json.get("stream"):
            calls[-1] = ("rewrite", json)
            return Response({"choices": [{"message": {"content": "search words"}}]})
        return Response({"choices": [{"delta": {"content": "Trả lời [1]"}}]})

    monkeypatch.setattr(upstream.requests, "post", post)
    return calls


def add_article(workspace, article, embedding):
    """Insert an article the way the data loader does: its id is the article id."""
    postgres.execute(
        "INSERT INTO knowledge (id, workspace_id, type, title, content, status, source_url) VALUES (%s, %s, 'text', %s, %s, 'ready', %s)",
        (article, workspace, article.title(), article, f"https://example.org/{article}"))
    postgres.execute(
        "INSERT INTO knowledge_chunks (workspace_id, knowledge_id, position, content, embedding) VALUES (%s, %s, 0, %s, %s::halfvec)",
        (workspace, article, f"About {article}", embedding))


def add_fact(article, src, dst, embedding, *, dst_embedding=None, relation="has_symptom", evidence=None):
    ids = [postgres.fetch_one(
        "INSERT INTO graph_nodes (name, type, embedding) VALUES (%s, 'other', %s::halfvec) "
        "ON CONFLICT (name, type) DO UPDATE SET name = EXCLUDED.name RETURNING id", (name, value))["id"]
        for name, value in ((src, embedding), (dst, dst_embedding or embedding))]
    postgres.execute(
        "INSERT INTO graph_edges (src, dst, relation, evidence_text, source_url, doc_id) VALUES (%s, %s, %s, %s, %s, %s)",
        (*ids, relation, evidence or f"{src} causes {dst}", f"https://example.org/{article}", article))


def test_workspace_and_vector_search(client, provider):
    for workspace in ("left", "right"):
        assert client.post("/api/v1/workspaces", json={"workspace_id": workspace}).status_code == 201
    response = client.post("/api/v1/workspaces/left/knowledge", json={
        "type": "text", "title": "Ví dụ", "content": "Tài liệu giả lập", "source_url": "https://example.org/1"})
    assert response.status_code == 201
    assert response.json()["status"] == "ready"

    # no graph tables here: the graph is skipped and the question still works
    found = client.post("/api/v1/workspaces/left/retrieve", json={"query": "Tài liệu", "graph": True}).json()
    assert found == {"facts": [], "items": [{
        "knowledge_id": response.json()["id"], "title": "Ví dụ", "source_url": "https://example.org/1",
        "content": "Tài liệu giả lập", "score": 1.0}]}
    assert client.post("/api/v1/workspaces/right/retrieve", json={"query": "Tài liệu"}).json() == {"items": [], "facts": []}
    assert client.post("/api/v1/workspaces/left/retrieve", json={"query": "x", "limit": 21}).status_code == 422

    faq = {"faqs": [{"id": "f1", "question": "Cúm là gì?", "answer": "Một bệnh"}]}
    assert client.post("/api/v1/workspaces/left/faqs", json=faq).status_code == 201
    answer = client.post("/api/v1/chat", json={"workspace_id": "left", "message": "Cúm là gì?"}).json()
    assert {"title": "Cúm là gì?", "source_url": None} in answer["sources"] and len(answer["sources"]) == 2


def test_reverse_graph_matches_terms_and_respects_workspace(client, provider, monkeypatch):
    for workspace in ("left", "right"):
        assert client.post("/api/v1/workspaces", json={"workspace_id": workspace}).status_code == 201
    for migration in MIGRATIONS:
        postgres.execute(migration.read_text(encoding="utf-8"), None)

    symptom, joint, condition, smoke = vector(1, 0), vector(0, 1), vector(-1, 0), vector(0, -1)
    names = [f"condition {index:02}" for index in range(12)]
    for index, name in enumerate(names):
        add_article("left", name, symptom)
        add_fact(name, name, "night sweats", vector(-1, -1) if index else condition,
                 dst_embedding=symptom, evidence="x" * 180)
    add_fact(names[-1], names[-1], "joint pain", vector(-1, -1), dst_embedding=joint)
    add_fact(names[0], names[0], "smoke exposure", condition, dst_embedding=smoke, relation="has_risk_factor")
    add_fact(names[1], names[1], "smoke exposure", vector(-1, -1), dst_embedding=smoke, relation="has_risk_factor",
             evidence="Avoid smoke exposure")  # advice does not make it a cause
    add_fact(names[0], "night sweats alias", "night sweats", symptom)
    add_fact(names[0], "unrelated condition", "other finding", vector(-1, -1), dst_embedding=vector(1, -1))
    add_article("right", "private", symptom)
    add_fact("private", "private condition", "night sweats", vector(-1, -1), dst_embedding=symptom)

    vectors = {"search": symptom, "night sweats": symptom, "joint pain": joint,
               names[0]: condition, "smoke exposure": smoke}
    batches = []

    def embed(workspace, texts, *args):
        batches.append(texts)
        return [json.loads(vectors[text]) for text in texts]

    monkeypatch.setattr(rag_service, "embed_texts", embed)

    def retrieve(*terms):
        return rag_service.retrieve("left", "question", "knowledge", graph=True, search="search", terms=terms)

    plain, old_facts = retrieve()
    assert old_facts == rag_service._graph_edges("left", symptom)[:rag_service.GRAPH_FACTS]
    assert len(old_facts) == 8

    passages, facts = retrieve("night sweats")
    assert batches == [["search"], ["search", "night sweats"]]
    assert passages == plain
    reverse = [fact for fact in facts if fact.get("reverse")]
    assert facts[:12] == reverse
    assert [fact["src"] for fact in reverse] == names
    assert all(fact["dst"] == "night sweats" and fact["evidence"] == "x" * 160 for fact in reverse)
    assert all(fact["source_id"] != "private" for fact in facts)
    assert len({(fact["src"], fact["relation"], fact["dst"]) for fact in facts}) == len(facts)

    _, facts = retrieve("night sweats", "joint pain")
    assert [fact["src"] for fact in facts[:2]] == [names[-1], names[-1]]
    assert {fact["dst"] for fact in facts[:2]} == {"night sweats", "joint pain"}
    for term in (names[0], "smoke exposure"):
        _, facts = retrieve(term)
        reverse = [fact for fact in facts if fact.get("reverse")]
        assert [(fact["src"], fact["relation"], fact["dst"]) for fact in reverse] == [
            (names[0], "has_risk_factor", "smoke exposure")]


def test_dense_chunks_caps_each_article_before_limiting_candidates(client):
    assert client.post("/api/v1/workspaces", json={"workspace_id": "left"}).status_code == 201
    add_article("left", "long", vector(1, 39 / 64))
    with postgres.connect() as connection, connection.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO knowledge_chunks (workspace_id, knowledge_id, position, content, embedding) "
            "VALUES ('left', 'long', %s, %s, %s::halfvec)",
            [(position, f"Passage {position}", vector(1, (39 - position) / 64)) for position in range(1, 40)],
        )
    for index in range(30):
        add_article("left", f"short-{index}", vector(1, 1 + index / 16))

    nearest = [("long", position) for position in (39, 38, 37)]
    for articles, expected in (
        (None, nearest + [(f"short-{index}", 0) for index in range(27)]),
        (["short-2", "long", "short-1"], nearest + [("short-1", 0), ("short-2", 0)]),
    ):
        rows = rag_service._dense_chunks("left", vector(1, 0), articles)
        assert [(row["source_id"], row["position"]) for row in rows] == expected
        scores = [row["score"] for row in rows]
        assert scores == sorted(scores, reverse=True)
        assert rows[0] == {"source": "knowledge", "source_id": "long", "position": 39, "title": "Long",
                           "source_url": "https://example.org/long", "content": "Passage 39", "score": 1.0}


def test_graph_adds_facts_and_candidates_of_this_workspace_only(client, provider, monkeypatch):
    monkeypatch.setattr(rag_service, "CANDIDATE_LIMIT", 1)  # plain retrieval finds only the nearest passage
    for workspace in ("left", "right"):
        client.post("/api/v1/workspaces", json={"workspace_id": workspace})
    for migration in MIGRATIONS:
        postgres.execute(migration.read_text(encoding="utf-8"), None)
    add_article("left", "nearest", vector(1, 0))  # has no graph record
    add_article("left", "asthma", vector(1, 1))
    add_article("right", "private", vector(1, 0))
    add_fact("asthma", "asthma", "wheezing", vector(1, 0.5))
    add_fact("private", "asthma", "private finding", vector(1, 0))  # shares a node with the left workspace
    postgres.execute("INSERT INTO graph_nodes (name, type) VALUES ('no embedding', 'other')")

    def retrieve(workspace, graph):
        return client.post(f"/api/v1/workspaces/{workspace}/retrieve", json={"query": "Hen", "graph": graph}).json()

    left = retrieve("left", True)
    assert left["facts"] == [{
        "src": "asthma", "relation": "has_symptom", "dst": "wheezing", "evidence": "asthma causes wheezing",
        "knowledge_id": "asthma", "title": "Asthma", "source_url": "https://example.org/asthma"}]
    assert [item["knowledge_id"] for item in left["items"]] == ["nearest", "asthma"]
    assert [fact["dst"] for fact in retrieve("right", True)["facts"]] == ["private finding"]
    plain = retrieve("left", False)
    assert plain["facts"] == [] and [item["knowledge_id"] for item in plain["items"]] == ["nearest"]

    provider.clear()
    question = {"workspace_id": "left", "message": "Hen có triệu chứng gì?"}
    answer = client.post("/api/v1/chat", json=question).json()
    assert answer["answer"] == "Trả lời [1]"
    assert answer["sources"] == [{"title": "Nearest", "source_url": "https://example.org/nearest"},
                                 {"title": "Asthma", "source_url": "https://example.org/asthma"}]
    assert [name for name, _ in provider] == ["rewrite", "embeddings", "rerank", "completions"]
    assert provider[1][1]["input"] == [provider[2][1]["query"]] == ["search words"]
    prompt = provider[-1][1]["messages"][0]["content"]
    assert '[2] asthma | has_symptom | wheezing | "asthma causes wheezing"' in prompt and "private" not in prompt

    stream = client.post("/api/v1/chat/stream", json=question).text
    events = [line[7:] for line in stream.splitlines() if line.startswith("event: ")]
    assert events == ["purpose", "route", "sources", "token", "done"]


def test_daily_limit_refunds_only_unpaid_failures_and_counts_retrieve(client, provider, monkeypatch):
    monkeypatch.setattr(settings, "DAILY_CHAT_LIMIT", 2)
    chat = "/api/v1/chat"
    question = {"workspace_id": "left", "message": "Cúm là gì?"}
    working = upstream.requests.post

    def reject_answer_only(url, **kwargs):
        if not kwargs["json"].get("stream"):
            return working(url, **kwargs)
        return type("Response", (), {"ok": False, "status_code": 402, "close": lambda self: None})()

    monkeypatch.setattr(upstream.requests, "post", reject_answer_only)
    assert client.post(chat, json=question | {"route": "chat"}).status_code == 503
    assert postgres.fetch_one("SELECT questions FROM chat_daily")["questions"] == 0

    assert client.post(chat, json=question).status_code == 503
    assert postgres.fetch_one("SELECT questions FROM chat_daily")["questions"] == 1
    assert [name for name, _ in provider] == ["rewrite", "embeddings"]

    monkeypatch.setattr(upstream.requests, "post", working)
    assert client.post("/api/v1/workspaces/left/retrieve", json={"query": question["message"]}).status_code == 200
    assert postgres.fetch_one("SELECT questions FROM chat_daily")["questions"] == 2
    calls = provider.copy()
    for path in (chat, f"{chat}/stream"):
        refused = client.post(path, json=question)
        assert refused.status_code == 429 and refused.json()["error"]["code"] == "daily_limit"
    assert provider == calls


def test_budget_counts_only_today_utc_and_blocks_at_the_cap(client, provider, monkeypatch):
    monkeypatch.setattr(settings, "DAILY_BUDGET_USD", 0.05)
    postgres.execute(
        "INSERT INTO ai_usage (operation, model, cost_usd, created_at) VALUES "
        "('test', '-', 1, date_trunc('day', now(), 'UTC') - INTERVAL '1 second'), "
        "('test', '-', 1, date_trunc('day', now(), 'UTC') + INTERVAL '24 hours')",
    )
    question = {"workspace_id": "left", "message": "Cúm là gì?", "route": "chat"}
    assert client.post("/api/v1/chat", json=question).status_code == 200
    postgres.execute("INSERT INTO ai_usage (operation, model, cost_usd) VALUES ('test', '-', 0.049)")
    calls = provider.copy()
    for path, body in (
        ("/api/v1/chat/stream", question),
        ("/api/v1/workspaces/left/retrieve", {"query": question["message"]}),
        ("/api/v1/workspaces/other/faqs", {"faqs": [{"question": "Q", "answer": "A"}]}),
    ):
        refused = client.post(path, json=body)
        assert refused.status_code == 429 and refused.json()["error"]["code"] == "daily_budget"
    assert provider == calls
    assert postgres.fetch_one("SELECT questions FROM chat_daily")["questions"] == 1


def test_connections_are_reused_and_dead_ones_replaced(client):
    first = postgres.fetch_one("SELECT pg_backend_pid() AS pid")["pid"]
    assert postgres.fetch_one("SELECT pg_backend_pid() AS pid")["pid"] == first
    with pytest.raises(psycopg.errors.UndefinedTable), postgres.connect() as connection:
        connection.execute("INSERT INTO workspaces (workspace_id, system_prompt) VALUES ('undone', '')")
        connection.execute("SELECT * FROM missing_table")
    assert postgres.fetch_one("SELECT * FROM workspaces") is None  # rolled back, connection still usable
    with psycopg.connect(os.environ["TEST_DATABASE_URL"], autocommit=True) as admin:
        admin.execute("SELECT pg_terminate_backend(%s, 5000)", (first,))
    assert postgres.fetch_one("SELECT pg_backend_pid() AS pid")["pid"] != first


def test_halfvec_migration_preserves_rows_and_indexes(client):
    schema_sql = (Path(__file__).parents[1] / "app" / "database" / "schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(postgres.DATABASE_URL) as conn:
        conn.execute(schema_sql)
        for table, index in (("faqs", "idx_faqs_embedding"), ("knowledge_chunks", "idx_chunks_embedding")):
            conn.execute(f"DROP INDEX {index}")
            conn.execute(f"ALTER TABLE {table} ALTER COLUMN embedding TYPE vector(1536) USING embedding::vector(1536)")
            conn.execute(f"CREATE INDEX {index} ON {table} USING hnsw (embedding vector_cosine_ops)")
        conn.execute("INSERT INTO workspaces (workspace_id, system_prompt) VALUES ('w', '')")
        conn.execute("INSERT INTO faqs (id, workspace_id, question, answer, embedding) VALUES ('f', 'w', 'q', 'a', %s::vector)", (vector(1, 0),))
        conn.execute("INSERT INTO knowledge (id, workspace_id, type, title, status) VALUES ('k', 'w', 'text', 't', 'ready')")
        conn.execute("INSERT INTO knowledge_chunks (workspace_id, knowledge_id, position, content, embedding) VALUES ('w', 'k', 0, 'c', %s::vector)", (vector(1, 0),))
        for migration in MIGRATIONS[:2]:
            conn.execute(migration.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO graph_nodes (name, type, embedding) VALUES ('n', 'other', %s::vector)", (vector(1, 0),))
        for table, key, expected in (("faqs", "id", "f"), ("knowledge_chunks", "knowledge_id", "k"), ("graph_nodes", "name", "n")):
            assert conn.execute(f"SELECT {key} FROM {table} ORDER BY embedding <=> %s::vector LIMIT 1", (vector(1, 0),)).fetchone()[0] == expected
        conn.execute(schema_sql)
        conn.execute(MIGRATIONS[2].read_text(encoding="utf-8"))
        indexes = ["idx_faqs_embedding", "idx_chunks_embedding", "idx_graph_nodes_embedding"]
        index_files = "SELECT relname, oid, relfilenode FROM pg_class WHERE relname = ANY(%s) AND pg_table_is_visible(oid) ORDER BY relname"
        before = conn.execute(index_files, (indexes,)).fetchall()
        assert len(before) == 3
        for table, key, expected in (("faqs", "id", "f"), ("knowledge_chunks", "knowledge_id", "k"), ("graph_nodes", "name", "n")):
            assert conn.execute(f"SELECT {key} FROM {table} ORDER BY embedding <=> %s::halfvec LIMIT 1", (vector(1, 0),)).fetchone()[0] == expected
            assert conn.execute("SELECT format_type(atttypid, atttypmod) FROM pg_attribute WHERE attrelid = %s::regclass AND attname = 'embedding'", (table,)).fetchone()[0] == "halfvec(1536)"
        conn.execute(schema_sql)
        for migration in MIGRATIONS:
            conn.execute(migration.read_text(encoding="utf-8"))
        assert conn.execute(index_files, (indexes,)).fetchall() == before


def test_answers_without_the_graph_until_its_vectors_are_converted(client):
    for migration in MIGRATIONS[:2]:
        postgres.execute(migration.read_text(encoding="utf-8"), None)
    assert rag_service._graph_edges("left", vector(1, 0)) == []
    assert rag_service._reverse_facts("left", [vector(1, 0)]) == []
