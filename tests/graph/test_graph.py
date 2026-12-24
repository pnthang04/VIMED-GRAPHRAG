import json
import os
import uuid

import pytest

from graph.cli import main
from graph.extract import extract
from graph.normalize import normalize
from graph.schema import Entity, parse_graph
from graph.load import load_graph, migrate
from graph.store import store_graph


class FakeLLM:
    def __init__(self, answers):
        self.answers = iter(answers)
        self.calls = 0

    def complete(self, prompt):
        self.calls += 1
        return next(self.answers)


PASSAGE = "High blood pressure causes headache"  # fictional


def payload():
    return json.dumps({"triples": [{"subject": "High blood pressure", "predicate": "has_symptom", "object": "headache", "evidence_text": PASSAGE}]})


def ner_payload():
    return json.dumps({"named_entities": [{"name": "High blood pressure", "type": "disease"},
                                           {"name": "headache", "type": "symptom"}]})


TYPED = json.dumps([{"name": "A", "type": "disease"}, {"name": "B", "type": "symptom"}])


def triple(subject="A", predicate="has_symptom", obj="B", evidence="A causes B"):
    return {"subject": subject, "predicate": predicate, "object": obj, "evidence_text": evidence}


@pytest.mark.parametrize("ner_array", [False, True])
@pytest.mark.parametrize("triples_array", [False, True])
def test_openie_accepts_arrays_and_objects(ner_array, triples_array):
    from graph.openie import LLMOPENIEModel

    items = [{"name": "A", "type": "disease"}, {"name": "B", "type": "symptom"}]
    ner = items if ner_array else {"named_entities": items}
    graph = [triple()] if triples_array else {"triples": [triple()]}
    model = LLMOPENIEModel(FakeLLM([json.dumps(ner), json.dumps(graph)]))
    assert model("A causes B") == {"named_entities": {"A": "disease", "B": "symptom"}, "triples": [triple()]}


def test_openie_rejects_invalid_bare_arrays():
    from graph.openie import LLMOPENIEModel

    with pytest.raises(ValueError, match="Invalid named_entities"):
        LLMOPENIEModel(FakeLLM(['[42]'])).ner("text")
    graph = LLMOPENIEModel(FakeLLM(['["A"]', '[{"subject": "A"}]']))("A")
    assert graph["triples"] == []


def test_entities_must_appear_in_passage_and_unknown_type_becomes_other():
    from graph.openie import LLMOPENIEModel

    items = [{"name": "A", "type": "nonsense"}, {"name": "invented", "type": "disease"}, "a"]
    assert LLMOPENIEModel(FakeLLM([json.dumps(items)])).ner("A causes B") == {"A": "other"}


def test_off_schema_and_malformed_triples_are_dropped():
    from graph.openie import LLMOPENIEModel

    bad = [triple(predicate="can"), triple(obj="cause"), triple(obj=""), triple(obj="A")]
    model = LLMOPENIEModel(FakeLLM([TYPED, json.dumps(bad + [triple(subject="a")])]))
    assert model("A causes B")["triples"] == [triple()]


def test_truncated_triple_array_is_rejected_not_nested():
    from graph.openie import LLMOPENIEModel

    truncated = '```json\n[\n  ' + json.dumps(triple()) + ',\n  {"subject": "A", "object": "'
    with pytest.raises(ValueError, match="Invalid or truncated JSON"):
        LLMOPENIEModel(FakeLLM([TYPED, truncated]))("A causes B")


def test_duplicate_triples_are_removed_and_fenced_array_parses():
    from graph.openie import LLMOPENIEModel

    fenced = "```json\n" + json.dumps([triple(), triple()]) + "\n```"
    graph = LLMOPENIEModel(FakeLLM([TYPED, fenced]))("A causes B")
    assert graph["triples"] == [triple()]


def test_title_missing_from_ner_can_be_a_subject():
    from graph.openie import LLMOPENIEModel

    ner = json.dumps([{"name": "cough", "type": "symptom"}])
    used = json.dumps([triple("croup", obj="cough", evidence="a cough")])
    graph = LLMOPENIEModel(FakeLLM([ner, used]), "Croup")("It causes a cough")
    assert graph["named_entities"] == {"cough": "symptom", "Croup": "other"}
    assert graph["triples"] == [triple("Croup", obj="cough", evidence="a cough")]

    unused = LLMOPENIEModel(FakeLLM([ner, "[]"]), "Croup")("It causes a cough")
    assert unused["named_entities"] == {"cough": "symptom"}


def test_entity_with_missing_name_key_is_repaired():
    from graph.openie import LLMOPENIEModel

    broken = '[{"name": "A", "type": "disease"}, {\n "B",\n "type": "symptom"}]'
    assert LLMOPENIEModel(FakeLLM([broken])).ner("A causes B") == {"A": "disease", "B": "symptom"}
    stray = '[{"name": "A", "type": "disease"}, {\n "B",\n "name": "B",\n "type": "symptom"}]'
    assert LLMOPENIEModel(FakeLLM([stray])).ner("A causes B") == {"A": "disease", "B": "symptom"}


def test_object_missing_from_ner_needs_whole_words_in_passage():
    from graph.openie import LLMOPENIEModel

    ner = json.dumps([{"name": "A", "type": "disease"}])
    answer = json.dumps([triple(obj="chest pain", evidence="chest pain"), triple(obj="hest", evidence="chest pain")])
    graph = LLMOPENIEModel(FakeLLM([ner, answer]))("A causes chest pain")
    assert graph["named_entities"] == {"A": "disease", "chest pain": "symptom"}
    assert [t["object"] for t in graph["triples"]] == ["chest pain"]


def test_shortened_evidence_is_rebuilt_from_the_passage():
    from graph.extract import locate_evidence

    text = "It is rare. Symptoms include: Neck pain Dizziness Fatigue"
    assert locate_evidence("Neck pain", text) == "Neck pain"
    for quote in ("Symptoms include: ... Dizziness", "Symptoms include: Dizziness"):
        assert locate_evidence(quote, text) == "Symptoms include: Neck pain Dizziness"
    assert locate_evidence("Symptoms include: fever", text) is None
    assert locate_evidence("Dizziness ... Symptoms include:", text) is None
    assert locate_evidence("Symptoms include: ... Fatigue", text.replace("Neck", "x" * 1000)) is None


def test_long_article_is_split_and_merged():
    from graph.openie import split_passage

    first = "A is rare. " + "Filler sentence. " * 86 + "A causes B."
    text = first + " What are the symptoms of A? a causes b."
    assert split_passage("Short text. What is A? A is rare.") == ["Short text. What is A? A is rare."]
    assert split_passage(text) == [first, "What are the symptoms of A? a causes b."]
    assert " ".join(split_passage("Some words here. " * 300)) == "Some words here. " * 300

    lower = json.dumps([{"name": "a", "type": "disease"}, {"name": "b", "type": "symptom"}])
    second = json.dumps([triple("a", obj="b", evidence="a causes b")])
    entities, relations = extract(FakeLLM([TYPED, json.dumps([triple()]), lower, second]), "", text)
    assert [e.name for e in entities] == ["A", "B"]
    assert [(r.src.name, r.dst.name, r.evidence_text) for r in relations] == [("A", "B", "A causes B")]


def test_scorer_matches_one_to_one_and_reproduces_documented_numbers():
    from eval.graph.score import main, match

    facts = [(["flu"], "has_symptom", ["fever"]), (["coronary artery disease"], "affects", ["heart"])]
    fever = {"src": "Flu", "relation": "has_symptom", "dst": "Fever"}
    other = {"src": "peripheral artery disease", "relation": "affects", "dst": "heart"}
    assert match(facts, [fever, fever, other]) == {0: 0}
    result = main()
    assert (result["precision"], result["recall"], result["unjudged"]) == (0.85, 0.713, 0)


def test_schema_and_normalization():
    assert normalize(Entity("  HIGH   blood pressure ", "disease")).name == "hypertension"
    with pytest.raises(ValueError):
        Entity("x", "unknown")
    with pytest.raises(ValueError):
        parse_graph({"entities": [], "relations": [{"src": 0, "dst": 1, "relation": "x", "evidence_text": "x"}]})


def test_extract_retries():
    llm = FakeLLM(["bad", "{}", ner_payload(), payload()])
    entities, relations = extract(llm, "title", PASSAGE)
    assert len(entities) == 2 and len(relations) == 1 and llm.calls == 4
    llm = FakeLLM(["bad"] * 3)
    with pytest.raises(ValueError):
        extract(llm, "title", "text")
    assert llm.calls == 3


def test_cli_dry_run(tmp_path, capsys):
    # Fictional illustrations, not real medical data.
    docs = [{"id": str(i), "title": "Imaginary article", "source_url": "https://example.invalid/" + str(i), "summary": PASSAGE} for i in range(3)]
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
                # public holds the vector type when the extension is already installed there
                cur.execute(psycopg.sql.SQL("SET search_path TO {}, public").format(psycopg.sql.Identifier(schema)))
                migrate(conn)
                entities, relations = extract(FakeLLM([ner_payload(), payload()]), "title", PASSAGE)
                store_graph(conn, entities, relations, "https://example.invalid", "1")
                store_graph(conn, entities, relations, "https://example.invalid", "1")
                cur.execute("SELECT count(*) FROM graph_nodes")
                assert cur.fetchone()[0] == 2
                cur.execute("SELECT count(*) FROM graph_edges")
                assert cur.fetchone()[0] == 1

                record = {"id": "1", "source_url": "https://example.invalid", "status": "ok",
                          "entities": [{"name": "Flu", "type": "disease"}, {"name": "fever", "type": "symptom"}],
                          "relations": [{"src": "Flu", "relation": "has_symptom", "dst": "fever", "evidence_text": "fever"}]}
                lines = [json.dumps(record), json.dumps({"id": "2", "status": "error"})]
                embedding = "[1" + ",0" * 1535 + "]"
                for _ in range(2):  # loading again replaces the article's edges and keeps node embeddings
                    assert load_graph(conn, lines) == {"articles": 1, "relations": 1, "skipped": 1}
                    cur.execute("UPDATE graph_nodes SET embedding = %s WHERE name = 'flu' AND embedding IS NULL", (embedding,))
                assert cur.rowcount == 0

                def read_during_load():
                    yield lines[0]
                    with psycopg.connect(dsn) as reader:  # the app must still be able to answer
                        reader.execute("SET lock_timeout = '2s'")
                        reader.execute(psycopg.sql.SQL("SELECT count(*) FROM {}.graph_nodes").format(psycopg.sql.Identifier(schema)))
                migrate(conn)  # nothing to change, but it still takes the lock
                assert load_graph(conn, read_during_load())["articles"] == 1
                cur.execute("SELECT s.name, e.relation, d.name FROM graph_edges e "
                            "JOIN graph_nodes s ON s.id = e.src JOIN graph_nodes d ON d.id = e.dst")
                assert cur.fetchall() == [("flu", "has_symptom", "fever")]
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
    assert len(model(PASSAGE)["named_entities"]) == 2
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


def test_object_type_must_match_relation_and_organisations_are_skipped():
    from graph.openie import LLMOPENIEModel

    ner = [{"name": "A", "type": "disease"}, {"name": "B", "type": "test"},
           {"name": "National Institute of B", "type": "other"}]
    wrong = triple(predicate="has_symptom")
    right = triple(predicate="diagnosed_by")
    model = LLMOPENIEModel(FakeLLM([json.dumps(ner), json.dumps([wrong, right])]))
    graph = model("A, B, National Institute of B")
    assert graph["named_entities"] == {"A": "disease", "B": "test"}
    assert graph["triples"] == [right]


def test_entity_score_against_human_labels():
    from eval.graph.entities import score

    articles = [{"id": "1", "title": "Familial breast cancer", "summary": "Breast cancer, gout and fever.",
                 "gold": [["Breast cancer", "SpecificDisease"], ["breast cancer", "Modifier"], ["gout", "SpecificDisease"],
                          ["Familial breast cancer", "SpecificDisease"]]},
                {"id": "2", "title": "Flu", "summary": "Flu.", "gold": [["flu", "SpecificDisease"]]}]
    names = [("breast cancer", "disease"), ("gout", "risk_factor"), ("fever", "disease"), ("invented", "disease")]
    answers = {"1#0": json.dumps([{"name": n, "type": t} for n, t in names]), "2#0": "not JSON"}
    assert score(articles, answers) == {
        "articles": 2, "gold": 4, "predicted": 2, "exact": {"precision": 0.5, "recall": 0.25, "f1": 0.333},
        "overlap": {"precision": 0.5, "recall": 0.5, "f1": 0.5}, "recall_any_type": 0.5, "unreadable_parts": 1}
