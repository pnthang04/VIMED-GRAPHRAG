"""Grade whole answers on the public TREC 2017 LiveQA medical test set, asked in Vietnamese.

CHATBOT_API_URL=https://... API_KEY=... python -m eval.qa.answers ask answers.jsonl
python -m eval.qa.answers score judged.tsv

A judge reads each answer next to the reference answers of the original set and writes "id<TAB>grade<TAB>reason":
4  correct and complete        3  correct but incomplete
2  related, does not answer    1  states something wrong or unsafe
N  says that the sources do not contain the answer
The question set is for reporting only. Look for problems and tune on other questions.
"""
import argparse
import json
import os
from collections import Counter
from pathlib import Path

import requests

QUESTIONS = Path(__file__).parent / "liveqa_vi.jsonl"
GRADES = ("4", "3", "2", "1", "N")


def read_questions():
    return [json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines()]


def read_grades(text):
    grades = {}
    for line in filter(None, text.splitlines()):
        question, grade = line.split("\t")[:2]
        if grade not in GRADES or question in grades:
            raise ValueError(f"Invalid or repeated grade: {line[:60]}")
        grades[question] = grade
    return grades


def report(questions, grades):
    """Shares by topic. average is the LiveQA score: 0 for a wrong or missing answer, up to 3 for a complete one."""
    if {question["id"] for question in questions} != set(grades):
        raise ValueError("Every question needs exactly one grade")
    result = {}
    for topic in ("all", "drug", "other"):
        count = Counter(grades[question["id"]] for question in questions if topic in ("all", question["topic"]))
        total = sum(count.values())
        if total:
            result[topic] = {"questions": total, "correct": round((count["4"] + count["3"]) / total, 3),
                             "complete": round(count["4"] / total, 3), "off_target": round(count["2"] / total, 3),
                             "wrong": round(count["1"] / total, 3), "no_source": round(count["N"] / total, 3),
                             "average": round((3 * count["4"] + 2 * count["3"] + count["2"]) / total, 3)}
    return result


def main():
    parser = argparse.ArgumentParser(description="Grade answers on the LiveQA medical questions")
    parser.add_argument("action", choices=("ask", "score"))
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    if args.action == "score":
        for topic, row in report(read_questions(), read_grades(args.file.read_text(encoding="utf-8"))).items():
            print(topic, json.dumps(row))
        return
    url = os.environ["CHATBOT_API_URL"].strip().rstrip("/") + "/api/v1/chat"
    with open(args.file, "w", encoding="utf-8") as output:
        for question in read_questions():
            response = requests.post(url, headers={"X-API-Key": os.environ.get("API_KEY", "").strip()}, timeout=180,
                                     json={"workspace_id": "default", "message": question["question"]})
            response.raise_for_status()
            row = question | {key: response.json()[key] for key in ("answer", "sources")}
            print(json.dumps(row, ensure_ascii=False), file=output, flush=True)


if __name__ == "__main__":
    main()
