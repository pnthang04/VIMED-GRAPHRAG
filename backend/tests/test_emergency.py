import unicodedata

import pytest

from app.services.emergency import (
    covers_poisoning, is_excess_alcohol, is_poisoning, mentions_poisoning, strip_accents, without_us_numbers,
)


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
    "Uống quá nhiều thuốc",
    "Uống quá nhiều tramadol",
    "Uống nhầm cà phê",
    "Ngộ độc trà",
    "Uống nhầm rượu methanol",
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


@pytest.mark.parametrize("drink", [
    "cà phê", "cafe", "trà", "sữa", "nước ngọt", "nước lọc", "nước có ga",
    "nước ép", "nước trái cây", "nước cam", "nước dừa", "nước mía", "nước",
    "nước?", "nước !", "nước có sao không?", "nước thì sao?", "nước mới bị đau bụng",
    "nước khi chạy", "nước trong ngày", "nước một lúc", "nước hàng ngày",
])
def test_too_much_of_an_everyday_drink_is_not_poisoning(drink):
    question = f"Uống quá nhiều {drink}"
    assert not is_poisoning(question)
    assert not is_poisoning(strip_accents(question))


@pytest.mark.parametrize("liquid", ["nước rửa", "nước tẩy", "nước lau", "nước giặt"])
def test_too_much_of_a_cleaning_liquid_is_poisoning(liquid):
    question = f"Bé uống quá nhiều {liquid}"
    assert is_poisoning(question)
    assert is_poisoning(strip_accents(question))


@pytest.mark.parametrize("text", [
    "Uống quá nhiều rượu",
    "uong qua nhieu bia",
    "Drank too much alcohol",
    "Drank too much beer",
    "Drank too much wine",
])
def test_too_much_alcohol_is_poisoning_with_a_source_filter_exception(text):
    assert is_poisoning(text)
    assert is_excess_alcohol(text)


def test_accidental_methanol_ingestion_has_no_source_filter_exception():
    assert not is_excess_alcohol("Uống nhầm rượu methanol")


@pytest.mark.parametrize("text", [
    "POISONING", "overdosed", "toxicity", "antidotes", "If you swallow this",
    "If someone swallows this", "a high dose", "HIGH DOSES",
])
def test_english_source_mentions_poisoning(text):
    assert mentions_poisoning(None, "Patient guide", text)


def test_unrelated_source_does_not_mention_poisoning():
    assert not mentions_poisoning(None, "", "Too much salt raises blood pressure.",
                                  "Excess weight", "nontoxic", "high dosage")
    assert not mentions_poisoning("if you", "swallow")


@pytest.mark.parametrize(("query", "title", "expected"), [
    ("food poisoning symptoms", "Food Poisoning (NIDDK)", True),
    ("lead poisoning symptoms in children", "Lead Poisoning", True),
    ("lead poisoning symptoms in children", "Food Poisoning", False),
    ("sleeping pill overdose first aid", "Opioid Overdose", False),
    ("opioid overdose signs", "Opioid Overdose", True),
    ("accidentally took someone else's heart medication risks", "Safe Opioid Use", False),
    ("lead poisoning symptoms", "Food Poisoning (Lead)", False),
    ("iron tablets ingestion", "Iron Supplement", True),
    ("high doses of vitamins and supplements", "Vitamin Supplements", False),
    ("CO poisoning 123", "CO Poisoning 123", False),
    ("Bà tôi uống nhầm 10 viên thuốc huyết áp", "Heroin", False),
])
def test_poisoning_source_requires_specific_title_overlap(query, title, expected):
    assert covers_poisoning(title, query, "Information about overdose") == expected


@pytest.mark.parametrize("title", [
    "Poisoning", "First Aid (MedlinePlus)", "Household Products", "Cleaning, Disinfecting, and Sanitizing",
])
def test_general_poisoning_sources_do_not_require_title_overlap(title):
    assert covers_poisoning(title, None, "If you swallow this")


def test_general_or_matching_title_still_requires_a_poisoning_mention():
    assert not covers_poisoning("First Aid", "iron overdose", "How to dress a cut")
    assert not covers_poisoning("Iron Tablets", "iron overdose", "Treats iron deficiency")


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
