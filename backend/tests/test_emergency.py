import unicodedata

import pytest

from app.services.emergency import is_poisoning, without_us_numbers


@pytest.mark.parametrize("text", [
    "Nghi NGỘ ĐỘC do nấm rừng",
    "ngo doc khi an ca",
    "Tôi bị trúng độc sau bữa tối",
    "trung doc sau khi an nam",
    "Dùng thuốc QUÁ LIỀU",
    "be uong qua lieu thuoc ho",
    "Uống nhầm chai nước rửa kính",
    "an nham trai cay dai",
    "Bé nuốt nhầm viên thuốc của mẹ",
    "Tôi lỡ uống một ngụm dung dịch lau sàn",
    "Lo tay an trai la",
    "Lỡ tay nuốt thuốc sát trùng",
    "Tôi uống quá nhiều viên sắt",
    "uong qua nhieu siro ho",
    "Symptoms of carbon monoxide POISONING",
    "I was poisoned by wild mushrooms",
    "Rat poison exposure",
    "Suspected acetaminophen overdose",
    "I overdosed on sleeping pills",
    "A child swallowed a cleaning tablet",
    "My toddler ingested dish soap",
    "Accidental ingestion of lamp oil",
    "I accidentally drank paint thinner",
    "My child accidentally ate a detergent pod",
    "I accidentally took my sister's pills",
    "Hôm nay tôi uống gấp đôi liều thuốc huyết áp",
    "What if I take a double dose of my heart medicine?",
    "My child ate one of my tablets",
])
def test_detects_poisoning(text):
    assert is_poisoning(text)


@pytest.mark.parametrize("text", [
    "Liều thuốc này cho người lớn là bao nhiêu?",
    "lieu dung thuoc nay the nao?",
    "Thuốc này có tác dụng phụ gì?",
    "uong nhieu nuoc co tot khong?",
    "Tôi có nên uống nhiều nước khi trời nóng?",
    "Tôi bị khó nuốt",
    "be bi kho nuot",
    "What is the usual dose of this medicine?",
    "What are the side effects of amlodipine?",
    "Difficulty swallowing after a sore throat",
    "",
    None,
])
def test_ordinary_questions_are_not_poisoning(text):
    assert not is_poisoning(text)


def test_accepts_decomposed_unicode():
    assert is_poisoning(unicodedata.normalize("NFD", "Tôi nghi bị ngộ độc"))


def test_checks_original_message_and_rewritten_query_independently():
    assert is_poisoning("Tôi lỡ uống thuốc của mẹ", None)
    assert is_poisoning("Tôi nên làm gì?", "accidental ingestion of iron tablets")
    assert not is_poisoning("Cách cho bé uống", "nhầm lẫn về thời điểm dùng")


@pytest.mark.parametrize("text, expected", [
    ("Call the poison center at 1-800-222-1222 now.", "Call the poison center at (US phone number removed) now."),
    ("Report side effects at 1-800-FDA-1088.", "Report side effects at (US phone number removed)."),
    ("Phone (301) 555-0100 or 301-555-0100", "Phone (US phone number removed) or (US phone number removed)"),
    ("Call 911 or go to a hospital", "Call 115 or go to a hospital"),
    ("Never delay calling 9-1-1", "Never delay calling 115"),
    ("131-MIBG scan, 100 CAPSULE bottle, 456 COPD patients", "131-MIBG scan, 100 CAPSULE bottle, 456 COPD patients"),
    ("Take 150 to 300 mg every 6 hours; study of 911 patients, 2010-2015, p 0.001",
     "Take 150 to 300 mg every 6 hours; study of 911 patients, 2010-2015, p 0.001"),
])
def test_us_phone_numbers_do_not_reach_the_model(text, expected):
    assert without_us_numbers(text) == expected
