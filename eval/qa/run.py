"""Compare plain retrieval with GraphRAG on questions.jsonl.

CHATBOT_API_URL=https://... API_KEY=... python -m eval.qa.run results.jsonl

Asks the backend's retrieve endpoint every question twice, without and with the graph. Each call costs one
query rewrite, one embedding and one rerank request. What was found for each question goes to the given file.
"""
import argparse
import json
import os
import time
import unicodedata
from pathlib import Path

import requests

QUESTIONS = Path(__file__).parent / "questions.jsonl"
MODES = {"plain": False, "graph": True}
LIMIT = 6  # the number of passages the chat model reads


def call(method, url, **kwargs):
    """Send a request, waiting up to about two minutes for a free server that has to wake up."""
    for wait in (5, 15, 30, 60, None):
        try:
            response = requests.request(method, url, timeout=120, **kwargs)
            problem = f"HTTP {response.status_code}"
            if response.status_code == 200:
                return response.json() if url.endswith("/retrieve") else None
            if response.status_code < 500 and response.status_code != 429:
                break
        except (requests.ConnectionError, requests.Timeout) as error:
            problem = type(error).__name__
        if wait:
            time.sleep(wait)
    raise SystemExit(f"{url} failed: {problem}")


def found(expected, answer):
    """What one call found: the rank of the first expected article among the passages, or None."""
    articles = [item["knowledge_id"] for item in answer["items"]]
    return {"rank": next((n for n, article in enumerate(articles, 1) if article in expected), None),
            "articles": articles, "score": answer["items"][0]["score"] if articles else 0, "facts": len(answer["facts"])}


def without_diacritics(text):
    """The way many people type Vietnamese: "Cúm lây thế nào?" becomes "Cum lay the nao?"."""
    text = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(char for char in text if not unicodedata.combining(char))


def reciprocal(row, mode):
    return 1 / row[mode]["rank"] if row[mode]["rank"] else 0


def mean(values):
    return round(sum(values) / len(values), 3)


def metrics(rows, mode):
    result = {f"hit@{k}": mean([reciprocal(row, mode) >= 1 / k for row in rows]) for k in (1, 3, LIMIT)}
    return result | {"mrr": mean([reciprocal(row, mode) for row in rows]),
                     f"all@{LIMIT}": mean([set(row["expected"]) <= set(row[mode]["articles"]) for row in rows]),
                     "top_score": mean([row[mode]["score"] for row in rows])}


def report(rows):
    """Metrics by question type. Questions the articles do not answer only have a top score."""
    result = {}
    for name in ("all", "single", "relation"):
        group = [row for row in rows if row["expected"] and name in ("all", row["type"])]
        if group:
            gains = [reciprocal(row, "graph") - reciprocal(row, "plain") for row in group]
            result[name] = {"questions": len(group), **{mode: metrics(group, mode) for mode in MODES},
                            "improved": sum(gain > 0 for gain in gains), "worse": sum(gain < 0 for gain in gains)}
    group = [row for row in rows if not row["expected"]]
    if group:
        result["none"] = {"questions": len(group),
                          **{mode: {"top_score": mean([row[mode]["score"] for row in group])} for mode in MODES}}
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Compare plain retrieval with GraphRAG")
    parser.add_argument("results", help="file for the per-question results (JSONL)")
    parser.add_argument("--no-diacritics", action="store_true", help="remove the Vietnamese diacritics from every question")
    args = parser.parse_args(argv)
    if not os.environ.get("CHATBOT_API_URL"):
        parser.error("set CHATBOT_API_URL to the backend's address")
    url = os.environ["CHATBOT_API_URL"].strip().rstrip("/")
    endpoint = f"{url}/api/v1/workspaces/{os.environ.get('WORKSPACE_ID') or 'default'}/retrieve"
    headers = {"X-API-Key": os.environ.get("API_KEY", "").strip()}
    questions = [json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines()]
    if args.no_diacritics:
        questions = [question | {"question": without_diacritics(question["question"])} for question in questions]
    print(f"{len(questions) * len(MODES)} retrieve calls: {len(questions)} questions, without and with the graph", flush=True)
    call("GET", f"{url}/health")
    rows = []
    with open(args.results, "w", encoding="utf-8") as output:
        for question in questions:
            row = question | {mode: found(question["expected"], call("POST", endpoint, headers=headers, json={
                "query": question["question"], "graph": graph, "limit": LIMIT})) for mode, graph in MODES.items()}
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), file=output, flush=True)
    for name, result in report(rows).items():
        print(name, json.dumps(result))


if __name__ == "__main__":
    main()
