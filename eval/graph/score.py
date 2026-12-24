"""Score extracted relations against the hand-written gold set.

python -m eval.graph.score [--show]

precision: share of predicted relations that are correct (matched to gold, or judged correct in judged.tsv)
recall:    share of gold facts that some predicted relation matches
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
STOPWORDS = {"a", "an", "the", "your", "their", "of", "or", "and", "in", "to"}


def tokens(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    return frozenset(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
                     for w in words if w not in STOPWORDS)


def same(name, aliases):
    """True if the name equals an alias, one contains the other's words, or at least half the words are shared."""
    a = tokens(name)
    for alias in aliases:
        b = tokens(alias)
        if a and b and (a <= b or b <= a or len(a & b) / len(a | b) >= 0.5):
            return True
    return False


def names_subject(name, aliases):
    """Stricter than same(): all words of an alias must be present, so "peripheral artery disease"
    does not match "coronary artery disease"."""
    return any(tokens(alias) and tokens(alias) <= tokens(name) for alias in aliases)


def load_gold(path=HERE / "gold.txt"):
    gold, doc, main = {}, None, []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("@"):
            doc, names = line[1:].split(" ", 1)
            main, gold[doc] = names.split("|"), []
            continue
        subject, _, rest = line.rpartition(" > ")
        relation, obj = rest.split(" ", 1)
        gold[doc].append((subject.split("|") if subject else main, relation, obj.split("|")))
    return gold


def match(facts, predicted):
    """One-to-one matching of predicted relations to gold facts (maximum bipartite matching)."""
    options = [[j for j, (subjects, relation, objects) in enumerate(facts)
                if relation == p["relation"] and names_subject(p["src"], subjects) and same(p["dst"], objects)]
               for p in predicted]
    owner = {}

    def assign(i, seen):
        for j in options[i]:
            if j not in seen:
                seen.add(j)
                if j not in owner or assign(owner[j], seen):
                    owner[j] = i
                    return True
        return False

    for i in range(len(predicted)):
        assign(i, set())
    return owner


def key(doc, p):
    return "\t".join((doc, p["src"], p["relation"], p["dst"]))


def load_judged(path=HERE / "judged.tsv"):
    """Verdicts (ok or wrong) for predicted relations that match no gold fact."""
    if not path.exists():
        return {}
    rows = [line.split("\t") for line in path.read_text(encoding="utf-8").splitlines() if line]
    return {"\t".join(row[:4]): row[4] for row in rows}


def main(show=False):
    gold, judged = load_gold(), load_judged()
    lines = (HERE / "predictions.jsonl").read_text(encoding="utf-8").splitlines()
    predictions = {r["id"]: r["relations"] for r in map(json.loads, lines)}
    total_gold = total_pred = hit = extra_ok = unjudged = 0
    for doc, facts in gold.items():
        predicted = predictions[doc]
        owner = match(facts, predicted)
        matched = set(owner.values())
        total_gold += len(facts)
        total_pred += len(predicted)
        hit += len(owner)
        for i, p in enumerate(predicted):
            if i in matched:
                continue
            verdict = judged.get(key(doc, p))
            extra_ok += verdict == "ok"
            unjudged += verdict is None
            if show and verdict is None:
                print(key(doc, p), "| ev:", p["evidence_text"][:160])
        if show:
            for j, (subjects, relation, objects) in enumerate(facts):
                if j not in owner:
                    print("MISSED", doc, subjects[0], relation, objects[0])
    result = {"articles": len(gold), "gold": total_gold, "predicted": total_pred, "matched": hit,
              "judged_ok": extra_ok, "unjudged": unjudged,
              "precision": round((hit + extra_ok) / total_pred, 3), "recall": round(hit / total_gold, 3)}
    print(json.dumps(result))
    return result


if __name__ == "__main__":
    main("--show" in sys.argv)
