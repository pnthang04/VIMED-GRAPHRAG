import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import load_medline as loader  # noqa: E402

# Fictional illustrations, not real medical data.
LONG = " ".join(f"word{n}" for n in range(500))
ARTICLES = [{"id": "imaginaryflu", "title": "Imaginary Flu", "summary": LONG, "source_url": "https://example.invalid/1"},
            {"id": "imaginarycold", "title": "Imaginary Cold", "summary": "Short text.", "source_url": "https://example.invalid/2"}]
RECORD = {"id": "imaginaryflu", "source_url": "https://example.invalid/1", "status": "ok",
          "entities": [{"name": "High blood pressure", "type": "disease"}, {"name": "headache", "type": "symptom"},
                       {"name": "unused", "type": "other"}],
          "relations": [{"src": "High blood pressure", "relation": "has_symptom", "dst": "headache", "evidence_text": "quote"}]}


def test_chunks_keep_the_size_limit_and_every_word():
    chunks = loader.chunk_text(LONG)
    assert len(chunks) > 1 and all(len(chunk) <= 1200 for chunk in chunks)
    words, position = LONG.split(), 0
    for before, after in zip(chunks, chunks[1:]):
        shared = next(n for n in range(len(after.split()), 0, -1) if before.split()[-n:] == after.split()[:n])
        assert 0 < len(" ".join(after.split()[:shared])) <= 150
        position += len(before.split()) - shared
        assert words[position:position + len(after.split())] == after.split()
    assert position + len(chunks[-1].split()) == len(words)
    assert loader.chunk_text("  a b ") == ["a b"] and loader.chunk_text(" ") == []


def test_chunks_match_the_backend_splitter():
    splitters = pytest.importorskip("langchain_text_splitters")
    splitter = splitters.RecursiveCharacterTextSplitter(chunk_size=1200, chunk_overlap=150, keep_separator=True,
                                                        separators=["\n# ", "\n## ", "\n### ", "\n\n", "\n", " ", ""])
    assert loader.chunk_text(LONG) == splitter.split_text(LONG)


def test_backend_settings_are_the_same():
    config = (ROOT / "backend/app/config.py").read_text(encoding="utf-8")
    assert f'EMBEDDING_MODEL_NAME: str = "{loader.EMBEDDING_MODEL}"' in config
    assert f"EMBEDDING_DIMENSIONS = {loader.DIMENSIONS}" in config
    assert "ViMed" in loader.system_prompt()


def test_only_new_changed_or_unfinished_articles_are_loaded():
    flu, cold = ARTICLES
    stored = {a["id"]: (a["title"], a["summary"], a["source_url"], loader.chunk_text(a["summary"])) for a in ARTICLES}
    assert loader.changed_articles(ARTICLES, {}) == ARTICLES
    assert loader.changed_articles(ARTICLES, stored) == []
    assert loader.changed_articles([flu, cold | {"summary": "New text."}], stored) == [cold | {"summary": "New text."}]
    unfinished = stored | {"imaginaryflu": (*stored["imaginaryflu"][:3], loader.chunk_text(LONG)[:1])}
    assert loader.changed_articles(ARTICLES, unfinished) == [flu]
    assert loader.changed_articles(ARTICLES, stored | {"imaginarycold": (*stored["imaginarycold"][:3], None)}) == [cold]


def test_only_changed_graph_records_are_loaded():
    stored = {"imaginaryflu": loader.edges(RECORD)}
    assert [(src.name, relation, dst.name) for src, relation, dst in loader.edges(RECORD)] == [("hypertension", "has_symptom", "headache")]
    failed = {"id": "imaginarycold", "status": "error"}
    assert loader.changed_records([RECORD, failed], {}) == [RECORD]
    assert loader.changed_records([RECORD, failed], stored) == []
    assert loader.changed_records([RECORD | {"relations": []}], stored) == [RECORD | {"relations": []}]


def test_dry_run_counts_only_linked_nodes_as_text_to_embed():
    result = loader.dry_run(ARTICLES, [RECORD])
    chunks = loader.chunk_text(LONG) + ["Short text."]
    characters = sum(map(len, chunks)) + len("hypertension") + len("headache")
    assert result == {"articles": 2, "articles_with_graph": 1, "chunks": len(chunks), "nodes": 3, "nodes_with_an_edge": 2,
                      "edges": 1, "texts_to_embed": len(chunks) + 2, "characters_to_embed": characters,
                      "rough_tokens": characters // 4}


class Response:
    def __init__(self, status_code, payload=None):
        self.status_code, self.payload = status_code, payload

    def json(self):
        return self.payload


def embed(monkeypatch, *responses):
    sent, answers = [], iter(responses)
    monkeypatch.setattr(requests, "post", lambda url, **kwargs: sent.append(kwargs) or next(answers))
    monkeypatch.setattr(loader.time, "sleep", lambda seconds: None)
    return sent, lambda: loader.embed_texts(["a", "b"], "SECRET-KEY", "https://example.invalid/", "model")


def test_embedding_request_retries_and_restores_the_order(monkeypatch):
    rows = [{"index": 1, "embedding": [2.0] * 1536}, {"index": 0, "embedding": [1.0] * 1536}]
    sent, run = embed(monkeypatch, Response(429), Response(503), Response(200, {"data": rows}))
    assert [vector[:4] for vector in run()] == ["[1.0", "[2.0"]
    assert len(sent) == 3 and sent[0]["json"] == {"model": "model", "input": ["a", "b"], "input_type": "search_document",
                                                  "dimensions": 1536, "encoding_format": "float"}


@pytest.mark.parametrize("status, calls", [(401, 1), (402, 1), (400, 1), (500, 4)])
def test_embedding_errors_stop_without_the_key(monkeypatch, status, calls):
    sent, run = embed(monkeypatch, *[Response(status)] * 4)
    with pytest.raises(loader.LoadError, match=str(status)) as error:
        run()
    assert len(sent) == calls and "SECRET-KEY" not in str(error.value)


@pytest.fixture
def files(tmp_path):
    articles, graph = tmp_path / "articles.jsonl", tmp_path / "graph.jsonl"
    articles.write_text("\n".join(map(json.dumps, ARTICLES)), encoding="utf-8")
    graph.write_text(json.dumps(RECORD), encoding="utf-8")
    return ["--articles", str(articles), "--graph", str(graph)]


def test_a_bad_connection_string_is_not_printed(files):
    result = subprocess.run([sys.executable, "scripts/load_medline.py", *files], cwd=ROOT, capture_output=True, text=True,
                            env=os.environ | {"OPENROUTER_API_KEY": "SECRET-KEY", "DATABASE_URL": "SECRET-URL"})
    output = result.stdout + result.stderr
    assert result.returncode == 1 and output.startswith("Stopped: ProgrammingError at line ")
    assert "SECRET" not in output


def test_a_failed_connection_shows_no_host_or_user(files, monkeypatch, capsys):
    def refuse(*args, **kwargs):
        raise loader.psycopg.OperationalError('connection to "SECRET-HOST" failed for user "SECRET-USER"')
    monkeypatch.setattr(loader.psycopg, "connect", refuse)
    monkeypatch.setenv("DATABASE_URL", "SECRET-URL")
    monkeypatch.setenv("OPENROUTER_API_KEY", "SECRET-KEY")
    with pytest.raises(SystemExit, match="Stopped: OperationalError at line") as error:
        loader.main(files)
    assert "SECRET" not in str(error.value) + "".join(capsys.readouterr()) and error.value.__suppress_context__


@pytest.mark.integration
def test_load_resume_and_replace_in_postgres():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not set")
    import psycopg

    texts = []

    def fake_embed(batch):
        texts.extend(batch)
        return ["[" + ",".join(["0.5"] * 1536) + "]"] * len(batch)

    def load(articles, records):
        texts.clear()
        loader.load_articles(url, articles, fake_embed)
        loader.load_nodes_and_edges(url, records, fake_embed)
        return list(texts)

    schema = "load_test_" + uuid.uuid4().hex
    url = f"{dsn}?options=-csearch_path%3D{schema}%2Cpublic"
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        admin.execute(f"CREATE SCHEMA {schema}")
        try:
            chunks = loader.chunk_text(LONG)
            assert load(ARTICLES, [RECORD]) == [*chunks, "Short text.", "headache", "hypertension"]
            assert load(ARTICLES, [RECORD]) == []
            admin.execute(f"UPDATE {schema}.knowledge_chunks SET embedding = NULL WHERE knowledge_id = 'imaginarycold'")
            assert load(ARTICLES, [RECORD]) == ["Short text."]

            changed = [ARTICLES[0] | {"summary": "New text."}, ARTICLES[1]]
            fever = RECORD | {"entities": [{"name": "High blood pressure", "type": "disease"}, {"name": "fever", "type": "symptom"}],
                              "relations": [RECORD["relations"][0] | {"dst": "fever"}]}
            assert load(changed, [fever]) == ["New text.", "fever"]
            rows = admin.execute(f"SELECT k.id, k.status, k.source_url, c.position, c.content FROM {schema}.knowledge k "
                                 f"JOIN {schema}.knowledge_chunks c ON c.knowledge_id = k.id ORDER BY k.id").fetchall()
            assert rows == [("imaginarycold", "ready", "https://example.invalid/2", 0, "Short text."),
                            ("imaginaryflu", "ready", "https://example.invalid/1", 0, "New text.")]
            embedded = admin.execute(f"SELECT name FROM {schema}.graph_nodes WHERE embedding IS NOT NULL ORDER BY name").fetchall()
            assert embedded == [("fever",), ("hypertension",)]  # headache lost its last edge
        finally:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")
