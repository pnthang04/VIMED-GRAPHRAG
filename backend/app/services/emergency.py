"""Emergency advice that must not depend on the model: poisoning, overdose and phone numbers."""
import re
import unicodedata

ADVICE = "**Nếu đã uống nhầm, uống quá liều hoặc bị ngộ độc: gọi 115 hoặc đến bệnh viện gần nhất ngay, mang theo bao bì.**"

_POISONING = re.compile(r"""
    \b(?:
        (?:ngo|trung)\s+doc
        | qua\s+lieu
        | (?:uong|an|nuot)\s+nham
        | lo(?:\s+tay)?\s+(?:uong|an|nuot)
        | uong\s+qua\s+nhieu
        | gap\s+doi\s+lieu
        | poison(?:ing|ed)?
        | overdos(?:e[ds]?|ing)
        | swallowed | ingested | ingestion
        | double\s+dose
        | (?:accidentally|child|baby|toddler|kid|son|daughter)\s+(?:drank|ate|took)
        | (?:drank|ate|took)\s+too\s+(?:much|many)
    )\b
""", re.IGNORECASE | re.VERBOSE)


US_PHONE = re.compile(r"""
    (?<![\w.-])(?:
        (?:\+?1[-. ])?(?:\(\d{3}\)[ -]?|\d{3}[-.])\d{3}[-.]\d{4}
        | 1-8\d\d-(?:[A-Z]{3}-\d{4}|[A-Z]{7})  # letters only after a toll-free prefix: 131-MIBG is a medicine
    )(?![\w-])
""", re.VERBOSE)
US_EMERGENCY = re.compile(r"\b(call|calling|dial|dialing|phone) 911\b|\b9-1-1\b", re.IGNORECASE)


def without_us_numbers(text: str) -> str:
    """The articles are American. The model copied the US poison line into answers for readers in Vietnam."""
    text = US_PHONE.sub("(US phone number removed)", text)
    return US_EMERGENCY.sub(lambda match: f"{match[1]} 115" if match[1] else "115", text)


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    unaccented = "".join(char for char in decomposed if not unicodedata.combining(char))
    return unaccented.replace("đ", "d").replace("Đ", "D")


def is_poisoning(*texts: str | None) -> bool:
    """Match each message or search query independently, with or without accents."""
    for text in texts:
        if text and _POISONING.search(strip_accents(text)):
            return True
    return False
