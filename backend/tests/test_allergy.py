import pytest

from app.services.allergy import allergy_warning, families_to_avoid, names_blocked_drug


@pytest.mark.parametrize(("message", "family"), [
    ("Tôi dị ứng penicillin. Nhiễm trùng tiểu dùng thuốc gì?", "penicillin"),
    ("Toi di ung amoxicilin", "penicillin"),
    ("Tôi mẫn cảm với Augmentin", "penicillin"),
    ("Sốc phản vệ do amoxiclav", "penicillin"),
    ("Ngoài penicillin, thuốc nào dùng được?", "penicillin"),
    ("Trừ clavulanate, còn gì khác?", "penicillin"),
    ("Tru amoxicilin, con gi khac?", "penicillin"),
    ("Tôi không dùng được cefazolin", "cephalosporin"),
    ("Tôi không uống được cephalexin", "cephalosporin"),
    ("Tôi không được dùng aspirin", "nsaid"),
    ("Tôi không được uống ibuprofen", "nsaid"),
    ("Cần tránh thuốc chống viêm không steroid", "nsaid"),
    ("I am allergic to naproxen", "nsaid"),
    ("NSAIDs allergy", "nsaid"),
    ("Other than nsaid, what else?", "nsaid"),
    ("Besides sulfamethoxazole, what else?", "sulfonamide"),
    ("Anything except sulfasalazine?", "sulfonamide"),
    ("I cannot take co-trimoxazole", "sulfonamide"),
    ("I can't take cotrimoxazole", "sulfonamide"),
    ("I can’t take Bactrim", "sulfonamide"),
    ("I avoid sulfa", "sulfonamide"),
    ("Dị ứng sulfamid", "sulfonamide"),
    ("Dị ứng sulfonamide", "sulfonamide"),
])
def test_detects_avoidance(message, family):
    assert families_to_avoid(message) == {family}


@pytest.mark.parametrize("message", [
    "Penicillin V là thuốc gì?",
    "Amoxicillin trị bệnh gì?",
    "Amoxicillin điều trị nhiễm trùng tiểu được không?",
    "Ăn trứng khi dùng penicillin được không?",
    "Penicillin có dự trữ ở nhà thuốc không?",
    "Thuốc bôi ngoài da có ibuprofen không?",
    "Ngoài ra, ibuprofen dùng khi nào?",
    "Dị ứng morphine sulfate",
    "Không dùng được morphin sulfat",
    "Uống thuốc tránh thai có dùng ibuprofen được không?",
    "Khám ngoại khoa được kê cefazolin để làm gì?",
])
def test_ordinary_questions_do_not_trigger(message):
    assert families_to_avoid(message) == set()


@pytest.mark.parametrize(("messages", "expected"), [
    (("Điều trị nhiễm trùng tiểu thế nào?", "Tôi dị ứng penicillin"), {"penicillin"}),
    (("Penicillin V là thuốc gì?", "Tôi có tiền sử dị ứng"), set()),
    (("Tôi cần tránh aspirin", "Dị ứng Bactrim"), {"nsaid", "sulfonamide"}),
])
def test_checks_each_user_message_independently(messages, expected):
    assert families_to_avoid(*messages) == expected


@pytest.mark.parametrize(("title", "families", "message", "blocked"), [
    ("Amoxicillin FDA label", {"penicillin"}, "Ngoài penicillin dùng thuốc gì?", True),
    ("Cefazolin FDA label", {"penicillin"}, "Ngoài penicillin dùng thuốc gì?", True),
    ("Cephalexin FDA label", {"penicillin"}, "Dị ứng penicillin có uống CEPHALEXIN được không?", False),
    ("Cefazolin FDA label", {"cephalosporin"}, "Dị ứng cephalexin thì dùng gì?", True),
    ("Amoxicillin FDA label", {"cephalosporin"}, "Dị ứng cephalexin thì dùng gì?", True),
    ("Meloxicam FDA label", {"nsaid"}, "Tôi không dùng được aspirin", True),
    ("Amoxicilin FDA label", {"penicillin"}, "Tôi dị ứng penicilin", True),
    ("Morphine sulfate FDA label", {"sulfonamide"}, "Dị ứng sulfa", False),
])
def test_source_title(title, families, message, blocked):
    assert names_blocked_drug(title, families, message) is blocked


@pytest.mark.parametrize(("answer", "families", "message", "names"), [
    ("Amoxicillin, CEFAZOLIN, rồi amoxicillin.", {"penicillin"}, "Ngoài penicillin?", "amoxicillin, cefazolin"),
    ("Cefazolin rồi Cephalexin.", {"penicillin"}, "Dị ứng penicillin có uống cephalexin được không?", "cefazolin"),
    ("Có nhắc penicillin và cephalexin.", {"penicillin"}, "Dị ứng penicillin có uống cephalexin được không?", None),
    ("Nói về morphine sulfate, morphin sulfat.", {"sulfonamide"}, "Dị ứng Bactrim", None),
    ("Azithromycin không thuộc nhóm penicillin.", {"penicillin"}, "Ngoài amoxicillin?", None),
    ("Dùng penicillin được.", {"penicillin"}, "Ngoài amoxicillin?", "penicillin"),
    ("Hãy hỏi bác sĩ.", {"nsaid"}, "Tôi dị ứng NSAID", None),
    ("Có nhắc amoxicillin.", set(), "Điều trị nhiễm trùng tiểu thế nào?", None),
])
def test_warning(answer, families, message, names):
    expected = (f"**Lưu ý: {names} cùng nhóm hoặc có thể dị ứng chéo với thuốc bạn cần tránh. "
                "Không tự dùng, hãy hỏi bác sĩ hoặc dược sĩ.**") if names else None
    assert allergy_warning(answer, families, message) == expected
