import json
import re

import pytest
import requests

from eval.qa import run


def answer(*articles, score=0.5):
    return {"items": [{"knowledge_id": article, "score": score} for article in articles], "facts": []}


def row(kind, expected, plain, graph):
    return {"type": kind, "expected": expected, "plain": run.found(expected, plain), "graph": run.found(expected, graph)}


def test_questions_are_well_formed():
    questions = [json.loads(line) for line in run.QUESTIONS.read_text(encoding="utf-8").splitlines()]
    assert len({q["id"] for q in questions}) == len({q["question"] for q in questions}) == len(questions)
    for question in questions:
        assert set(question) == {"id", "type", "question", "expected"}
        assert question["type"] in {"single", "relation", "none"}
        assert bool(question["expected"]) == (question["type"] != "none")
        assert len(set(question["expected"])) == len(question["expected"])
        assert all(re.fullmatch(r"[a-z0-9]+", article) for article in question["expected"])


def test_metrics_on_a_hand_checked_example():
    rows = [row("single", ["a"], answer("a", "x"), answer("x", "a")),                   # rank 1, then 2
            row("single", ["b"], answer("x", "x", "x", "b"), answer("x", "b", "b")),    # rank 4, then 2
            row("relation", ["c", "d"], answer("x", "y"), answer("x", "y", "d", "c")),  # not found, then 3
            row("none", [], answer("x", score=0.2), answer("x", score=0.4))]
    result = run.report(rows)
    assert result["all"] == {
        "questions": 3,
        "plain": {"hit@1": 0.333, "hit@3": 0.333, "hit@6": 0.667, "mrr": 0.417, "all@6": 0.667, "top_score": 0.5},  # (1 + 1/4 + 0) / 3
        "graph": {"hit@1": 0, "hit@3": 1, "hit@6": 1, "mrr": 0.444, "all@6": 1, "top_score": 0.5},                  # (1/2 + 1/2 + 1/3) / 3
        "improved": 2, "worse": 1}
    assert result["single"]["questions"] == 2 and result["single"]["plain"]["mrr"] == 0.625
    assert (result["relation"]["improved"], result["relation"]["worse"]) == (1, 0)
    assert result["none"] == {"questions": 1, "plain": {"top_score": 0.2}, "graph": {"top_score": 0.4}}


def test_no_passage_is_a_miss():
    assert run.found(["a"], answer()) == {"rank": None, "articles": [], "score": 0, "facts": 0}


def test_call_waits_for_a_cold_server_but_not_for_a_refusal(monkeypatch):
    class Response:
        def __init__(self, status_code):
            self.status_code = status_code

        def json(self):
            return {"items": []}

    def serve(*statuses):
        answers = iter(statuses)

        def request(method, url, **kwargs):
            status = next(answers)
            if status is None:
                raise requests.ConnectionError("asleep")
            return Response(status)
        monkeypatch.setattr(requests, "request", request)

    monkeypatch.setattr(run.time, "sleep", lambda seconds: None)
    serve(None, 502, 200)
    assert run.call("POST", "https://example.invalid/retrieve") == {"items": []}
    serve(401)
    with pytest.raises(SystemExit, match="HTTP 401"):
        run.call("POST", "https://example.invalid/retrieve")


def test_main_asks_every_question_in_both_modes(monkeypatch, tmp_path, capsys):
    sent = []

    def call(method, url, **kwargs):
        sent.append((method, url, kwargs))
        return answer("appendicitis")
    monkeypatch.setattr(run, "call", call)
    monkeypatch.setenv("CHATBOT_API_URL", "https://example.invalid/")
    monkeypatch.setenv("API_KEY", "SECRET-KEY")
    monkeypatch.delenv("WORKSPACE_ID", raising=False)
    results = tmp_path / "results.jsonl"
    run.main([str(results)])
    questions = run.QUESTIONS.read_text(encoding="utf-8").splitlines()
    assert sent[0][:2] == ("GET", "https://example.invalid/health")
    assert len(sent) == 1 + 2 * len(questions) and len(results.read_text(encoding="utf-8").splitlines()) == len(questions)
    assert sent[1][1] == "https://example.invalid/api/v1/workspaces/default/retrieve"
    assert [kwargs["json"]["graph"] for _, _, kwargs in sent[1:3]] == [False, True]
    output = capsys.readouterr().out
    assert output.startswith(f"{2 * len(questions)} retrieve calls") and "SECRET-KEY" not in output
