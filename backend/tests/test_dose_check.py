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


def test_text_that_arrived_before_a_failure_is_shown():
    def tokens():
        yield "Một phần"
        raise UpstreamError("dropped")
    answer = only_sourced_amounts(tokens(), "")
    assert next(answer) == "Một phần"
    with pytest.raises(UpstreamError):
        next(answer)
