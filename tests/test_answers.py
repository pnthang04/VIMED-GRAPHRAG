import pytest

from eval.qa.answers import read_grades, read_questions, report


def test_questions_cover_the_whole_public_set():
    questions = read_questions()
    assert [question["id"] for question in questions] == [f"TQ{number}" for number in range(1, 105)]
    assert {question["topic"] for question in questions} == {"drug", "other"}
    assert all(question["question"].strip() and question["english"].strip() for question in questions)


def test_report_by_topic():
    questions = [{"id": "a", "topic": "drug"}, {"id": "b", "topic": "other"}, {"id": "c", "topic": "other"}]
    result = report(questions, read_grades("a\tN\tno drug source\nb\t4\t\nc\t1\twrong dose\n"))
    assert result["all"] == {"questions": 3, "correct": 0.333, "complete": 0.333, "off_target": 0.0, "wrong": 0.333,
                             "no_source": 0.333, "average": 1.0}
    assert result["drug"]["no_source"] == 1 and result["other"]["wrong"] == 0.5


def test_a_missing_repeated_or_unknown_grade_is_refused():
    for text in ("a\t5\t", "a\t4\t\na\t3\t"):
        with pytest.raises(ValueError):
            read_grades(text)
    with pytest.raises(ValueError):
        report([{"id": "a", "topic": "drug"}], {})
