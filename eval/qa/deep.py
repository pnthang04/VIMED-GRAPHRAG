"""Does retrieval bring the exact fact? Compare plain retrieval with GraphRAG on deep_questions.jsonl.

CHATBOT_API_URL=https://... API_KEY=... python -m eval.qa.deep results.jsonl

run.py asks for the right article; here one of the passages must state the answer itself: a threshold, a drug,
an interval. Every pattern in "answer" has to match the same passage.

The settings were chosen on deep_questions.jsonl. deep_questions_new.jsonl was written afterwards, about other
diseases, and nothing may be tuned on it: --questions eval/qa/deep_questions_new.jsonl
"""
import argparse
import json
import os
import re
from pathlib import Path

from eval.qa.run import LIMIT, MODES, call, mean

QUESTIONS = Path(__file__).parent / "deep_questions.jsonl"
NEW_QUESTIONS = Path(__file__).parent / "deep_questions_new.jsonl"


def fact_rank(patterns, items):
    """The rank of the first passage that states the answer, or None."""
    return next((n for n, item in enumerate(items, 1)
                 if all(re.search(pattern, item["content"], re.I) for pattern in patterns)), None)


def report(rows):
    return {mode: {"questions": len(rows),
                   **{f"fact@{k}": mean([bool(row[mode]) and row[mode] <= k for row in rows]) for k in (1, 3, LIMIT)}}
            for mode in MODES}


def main():
    parser = argparse.ArgumentParser(description="Compare plain retrieval with GraphRAG on questions about exact facts")
    parser.add_argument("output")
    parser.add_argument("--questions", type=Path, default=QUESTIONS)
    args = parser.parse_args()
    base, headers = os.environ["CHATBOT_API_URL"].rstrip("/"), {"X-API-Key": os.environ["API_KEY"]}
    rows = []
    with open(args.output, "w", encoding="utf-8") as out:
        for question in map(json.loads, args.questions.read_text(encoding="utf-8").splitlines()):
            for mode, graph in MODES.items():
                answer = call("POST", f"{base}/api/v1/workspaces/default/retrieve", headers=headers,
                              json={"query": question["question"], "graph": graph, "limit": LIMIT})
                question[mode] = fact_rank(question["answer"], answer["items"])
            rows.append(question)
            print(json.dumps(question, ensure_ascii=False), file=out, flush=True)
    print(json.dumps(report(rows), indent=1))


if __name__ == "__main__":
    main()
