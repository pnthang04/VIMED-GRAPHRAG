import json
import re

from eval.qa.deep import NEW_QUESTIONS, QUESTIONS, fact_rank, report
from scripts.select_gov import clean, disease_of, select


def page(url, text, name="a"):
    return {"article": {"id": name, "title": "Treatment (CDC)", "source_url": url, "summary": text}}


def test_one_passage_must_state_the_whole_answer():
    items = [{"content": "Give tPA."}, {"content": "Within 3 hours."}, {"content": "tPA is given within 3 hours."}]
    assert fact_rank(["tPA", "3 hours"], items) == 3
    assert fact_rank(["tPA", "9 hours"], items) is None


def test_report_counts_missing_facts():
    result = report([{"plain": 1, "graph": None}, {"plain": 5, "graph": 2}])
    assert result["plain"] == {"questions": 2, "fact@1": 0.5, "fact@3": 0.5, "fact@6": 1.0}
    assert result["graph"]["fact@3"] == 0.5


def test_questions_are_usable():
    old, new = ([json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
                for path in (QUESTIONS, NEW_QUESTIONS))
    assert (len(old), len(new)) == (36, 45) and len({row["id"] for row in old + new}) == 81
    assert not {row["disease"] for row in old} & {row["disease"] for row in new}  # nothing was tuned on the new ones
    assert all(re.compile(pattern) for row in old + new for pattern in row["answer"])


def test_disease_comes_from_the_address():
    assert disease_of("https://www.cdc.gov/tb/treatment/index.html") == "Tuberculosis"
    assert disease_of("https://www.cdc.gov/tb-other/index.html") is None
    assert disease_of("https://www.cdc.gov/tornadoes/index.html") is None


def test_clean_drops_boilerplate_and_references():
    text = "Language switcher. TB is treated. Take isoniazid. Call 1-800-232-4636. References. Smith J et al."
    assert clean(text) == "TB is treated. Take isoniazid."


def test_select_drops_duplicates_and_other_topics():
    text = "Take the medicine every day. " * 30
    records = [page("https://www.cdc.gov/tb/treatment/index.html", text), page("https://www.cdc.gov/tb/treatment/", text, "b"),
               page("https://www.cdc.gov/tb/stigma/", text + "More.", "c"), page("https://www.cdc.gov/ticks/", text + "Else.", "d"),
               {"status": 404}]
    assert [(a["id"], a["disease"]) for a in select(records)] == [("a", "Tuberculosis")]
