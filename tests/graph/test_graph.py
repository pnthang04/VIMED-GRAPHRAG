import json
import os
import uuid
from pathlib import Path

import pytest

from graph.cli import main
from graph.extract import extract
from graph.normalize import normalize
from graph.schema import Entity, parse_graph
from graph.store import store_graph


class FakeLLM:
    def __init__(self, answers):
        self.answers = iter(answers)
        self.calls = 0

    def complete(self, prompt):
        self.calls += 1
        return next(self.answers)


def payload():
    return json.dumps({"triples": [{"subject": "High blood pressure", "predicate": "associated with", "object": "headache", "evidence_text": "fictional evidence"}]})


def ner_payload():
    return json.dumps({"named_entities": ["High blood pressure", "headache"]})


@pytest.mark.parametrize("ner_array", [False, True])
@pytest.mark.parametrize("triples_array", [False, True])
def test_openie_accepts_arrays_and_objects(ner_array, triples_array):
    from graph.openie import LLMOPENIEModel

    names = ["A", "B"]
    triples = [{"subject": "A", "predicate": "relates to", "object": "B",
                "evidence_text": "A relates to B"}]
    ner = names if ner_array else {"named_entities": names}
    graph = triples if triples_array else {"triples": triples}
    model = LLMOPENIEModel(FakeLLM([json.dumps(ner), json.dumps(graph)]))
    assert model("A relates to B") == {"named_entities": names, "triples": triples}


def test_openie_rejects_invalid_bare_arrays():
    from graph.openie import LLMOPENIEModel

    with pytest.raises(ValueError, match="Invalid named_entities"):
        LLMOPENIEModel(FakeLLM(['[42]'])).ner("text")
    graph = LLMOPENIEModel(FakeLLM(['["A"]', '[{"subject": "A"}]']))("text")
    assert graph["triples"] == []


def test_malformed_triple_is_dropped_and_others_kept():
    from graph.openie import LLMOPENIEModel

    good = {"subject": "A", "predicate": "is", "object": "B", "evidence_text": "A is B"}
    bad = {"subject": "A", "predicate": "is not", "object": "", "evidence_text": "A is not"}
    graph = LLMOPENIEModel(FakeLLM(['["A"]', json.dumps([bad, good])]))("A is B")
    assert graph["triples"] == [good]


def test_schema_and_normalization():
    assert normalize(Entity("  HIGH   blood pressure ", "disease")).name == "hypertension"
    with pytest.raises(ValueError):
        Entity("x", "unknown")
    with pytest.raises(ValueError):
        parse_graph({"entities": [], "relations": [{"src": 0, "dst": 1, "relation": "x", "evidence_text": "x"}]})


def test_extract_retries():
    llm = FakeLLM(["bad", "{}", ner_payload(), payload()])
    entities, relations = extract(llm, "title", "fictional evidence")
    assert len(entities) == 2 and len(relations) == 1 and llm.calls == 4
    llm = FakeLLM(["bad"] * 3)
    with pytest.raises(ValueError):
        extract(llm, "title", "text")
    assert llm.calls == 3


def test_cli_dry_run(tmp_path, capsys):
    # Fictional illustrations, not real medical data.
    docs = [{"id": str(i), "title": "Imaginary article", "source_url": "https://example.invalid/" + str(i), "summary": "fictional evidence"} for i in range(3)]
    path = tmp_path / "examples.jsonl"
    path.write_text("\n".join(json.dumps(doc) for doc in docs), encoding="utf-8")
    main([str(path), "--dry-run"], llm=FakeLLM([ner_payload(), payload()] * 3))
    assert len(capsys.readouterr().out.splitlines()) == 3


@pytest.mark.integration
def test_store_postgres():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "graph_test_" + uuid.uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(psycopg.sql.SQL("CREATE SCHEMA {} ").format(psycopg.sql.Identifier(schema)))
            try:
                cur.execute(psycopg.sql.SQL("SET search_path TO {} ").format(psycopg.sql.Identifier(schema)))
                cur.execute(Path("graph/migrations/001_graph.sql").read_text(encoding="utf-8"))
                entities, relations = extract(FakeLLM([ner_payload(), payload()]), "title", "fictional evidence")
                store_graph(conn, entities, relations, "https://example.invalid", "1")
                store_graph(conn, entities, relations, "https://example.invalid", "1")
                cur.execute("SELECT count(*) FROM graph_nodes")
                assert cur.fetchone()[0] == 2
                cur.execute("SELECT count(*) FROM graph_edges")
                assert cur.fetchone()[0] == 1
            finally:
                cur.execute("SET search_path TO public")
                cur.execute(psycopg.sql.SQL("DROP SCHEMA {} CASCADE").format(psycopg.sql.Identifier(schema)))


def test_openie_interface_and_imports():
    import subprocess
    import sys

    from graph.extract import GraphExtractor
    from graph.openie import BaseOPENIEModel

    model = GraphExtractor(FakeLLM([ner_payload(), payload()]), "title")
    assert isinstance(model, BaseOPENIEModel)
    assert len(model("fictional evidence")["named_entities"]) == 2
    script = (
        "import sys; import graph.cli, graph.extract, graph.normalize, graph.openie, "
        "graph.schema, graph.store; "
        "assert not any(x.split('.')[0] in {'torch', 'transformers', 'gfmrag', 'langchain', 'langchain_core', 'langchain_openai'} "
        "for x in sys.modules)"
    )
    subprocess.run([sys.executable, "-c", script], check=True)


def test_invalid_ner_schema_and_unsupported_evidence():
    from graph.openie import LLMOPENIEModel

    with pytest.raises(ValueError):
        LLMOPENIEModel(FakeLLM(['{"named_entities": [42]}'])).ner("text")
    triple = json.dumps({"triples": [{"subject": "A", "predicate": "causes",
                                       "object": "B", "evidence_text": "absent"}]})
    _, relations = extract(FakeLLM(['{"named_entities": ["A", "B"]}', triple]), "", "A and B")
    assert relations == []


def test_truncated_triple_array_is_rejected_not_nested():
    from graph.openie import LLMOPENIEModel

    truncated = ('```json\n[\n  {"subject": "A", "predicate": "is", "object": "B", '
                 '"evidence_text": "A is B"},\n  {"subject": "A", "predicate": "can", "object": "')
    with pytest.raises(ValueError, match="Invalid or truncated JSON"):
        LLMOPENIEModel(FakeLLM(['["A"]', truncated]))("A is B")


def test_duplicate_triples_are_removed_and_fenced_array_parses():
    from graph.openie import LLMOPENIEModel

    triple = {"subject": "A", "predicate": "is", "object": "B", "evidence_text": "A is B"}
    fenced = "```json\n" + json.dumps([triple, triple]) + "\n```"
    graph = LLMOPENIEModel(FakeLLM(['["A"]', fenced]))("A is B")
    assert graph["triples"] == [triple]
