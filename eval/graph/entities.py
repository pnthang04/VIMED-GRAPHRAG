"""Score extracted disease names against human labels: the NCBI Disease test set, 100 PubMed abstracts.

python -m eval.graph.entities test.jsonl answers.jsonl

test.jsonl:    {"id", "title", "summary", "gold": [[name, category], ...]}
answers.jsonl: {"id": "<abstract id>#<part number>", "ner_raw": <model output>}

Names are compared once per abstract, ignoring case. The corpus labels diseases only.
exact:   the same name
overlap: one name contains the other as whole words ("breast cancer" and "familial breast cancer")
recall_any_type: exact recall if a name counts whatever type the model gave it
"""
import json
import sys

from graph.openie import LLMOPENIEModel, split_passage


class Answer:
    def __init__(self, text):
        self.text = text

    def complete(self, prompt):
        return self.text


def overlaps(name, others):
    return any(f" {name} " in f" {other} " or f" {other} " in f" {name} " for other in others)


def score(articles, answers):
    total = dict.fromkeys(("gold", "predicted", "exact", "overlap_predicted", "overlap_gold", "any_type", "unreadable"), 0)
    for article in articles:
        types = {}
        for n, part in enumerate(split_passage(article["summary"])):
            try:
                found = LLMOPENIEModel(Answer(answers[f"{article['id']}#{n}"]), article["title"]).ner(part)
            except ValueError:
                total["unreadable"] += 1
                continue
            for name, kind in found.items():
                types.setdefault(name.lower(), set()).add(kind)
        gold = {name.lower() for name, _ in article["gold"]}
        predicted = {name for name, kinds in types.items() if "disease" in kinds}
        total["gold"] += len(gold)
        total["predicted"] += len(predicted)
        total["exact"] += len(gold & predicted)
        total["overlap_predicted"] += sum(overlaps(name, gold) for name in predicted)
        total["overlap_gold"] += sum(overlaps(name, predicted) for name in gold)
        total["any_type"] += len(gold & set(types))

    def rates(right_predicted, right_gold):
        precision, recall = right_predicted / max(total["predicted"], 1), right_gold / max(total["gold"], 1)
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        return {"precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3)}

    return {"articles": len(articles), "gold": total["gold"], "predicted": total["predicted"],
            "exact": rates(total["exact"], total["exact"]),
            "overlap": rates(total["overlap_predicted"], total["overlap_gold"]),
            "recall_any_type": round(total["any_type"] / max(total["gold"], 1), 3), "unreadable_parts": total["unreadable"]}


def read(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


if __name__ == "__main__":
    print(json.dumps(score(read(sys.argv[1]), {row["id"]: row["ner_raw"] for row in read(sys.argv[2])}), indent=1))
