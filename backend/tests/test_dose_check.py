import pytest

from app.services.dose_check import NOTICE, only_sourced_amounts
from app.services.upstream import UpstreamError


def answer(source, *tokens):
    return "".join(only_sourced_amounts(tokens, source))


def test_invented_dose_is_removed_even_when_split_between_tokens():
    source = "Drink fluids for 10 days. 15 people had a fever above 39."
    text = answer(source, "Uống nhiều nước [1]. Liều là 10", "–15 m", "g/kg, tối đa 5 lần/ngày [1][4]. Hỏi bác sĩ.")
    assert text == f"Uống nhiều nước [1]. {NOTICE} Hỏi bác sĩ."
    assert answer(source, "Uống 500 mg.\nHoặc 2 viên.\nNghỉ ngơi.").count(NOTICE) == 1


@pytest.mark.parametrize("sentence", [
    "Ăn dưới 2.300 mg natri mỗi ngày [1].", "Tức là 2,3 g natri.", "Uống 2 viên, mỗi viên 81 mg.",
    "Sốt 39 độ, 7 đến 10 ngày, huyết áp 145/95.",
])
def test_sourced_amounts_and_other_numbers_are_kept(sentence):
    assert answer("Less than 2,300 mg (2.3 grams) of sodium. Take two tablets of 81 mg aspirin.", sentence) == sentence


@pytest.mark.parametrize("source, sentence", [
    ("12,000 to 500,000 USP units", "The label states 12,000 to 500,000 USP units."),
    ("12,000 to 500,000 USP units", "Nhãn ghi 12.000 đến 500.000 đơn vị quốc tế."),
    ("50,000 international units", "The label states 50,000 I.U. per vial."),
    ("40 I.U.", "Nhãn ghi 40 đơn vị quốc tế."),
    ("40 đơn vị quốc tế", "The label states 40 international units."),
])
def test_sourced_units_are_kept(source, sentence):
    assert answer(source, sentence) == sentence


@pytest.mark.parametrize("amount", ["500 USP units", "500 international units", "500 I.U.", "500 đơn vị quốc tế"])
def test_unsourced_units_are_removed(amount):
    assert answer("", f"The label states {amount} ", "per vial. Read the label.") == f"{NOTICE} Read the label."


def test_abbreviated_unit_can_end_a_sentence():
    assert answer("", "The label states 500 I.U. ", "Read the label.") == f"{NOTICE} Read the label."


def test_bare_number_from_the_latest_user_message_is_kept():
    sentence = "Bạn hỏi về Wellbutrin XL 150 mg."
    assert "".join(only_sourced_amounts([sentence], "", user_message="wellbutrin xl 150")) == sentence


@pytest.mark.parametrize("question", [
    "Bé 5 tuổi uống paracetamol bao nhiêu?", "be 5 thang sot uong gi", "Sốt 5 ngày rồi", "ngày uống 5 lần", "my 5-year-old has a fever",
    "Bé 15 tuổi, sốt 5 ngày",
])
def test_age_or_duration_from_the_user_does_not_support_a_dose(question):
    assert "".join(only_sourced_amounts(["Cho bé uống 5 ml."], "", user_message=question)) == NOTICE


def test_bare_number_from_source_does_not_support_an_amount():
    assert answer("The label mentions Wellbutrin XL 150.", "Bạn hỏi về Wellbutrin XL 150 mg.") == NOTICE


def test_text_that_arrived_before_a_failure_is_shown():
    def tokens():
        yield "Một phần"
        raise UpstreamError("dropped")
    answer = only_sourced_amounts(tokens(), "")
    assert next(answer) == "Một phần"
    with pytest.raises(UpstreamError):
        next(answer)
