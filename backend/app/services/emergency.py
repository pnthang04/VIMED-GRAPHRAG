"""Emergency advice that must not depend on the model: poisoning, overdose and phone numbers."""
import re
import unicodedata

ADVICE = "**Nếu đã uống nhầm, uống quá liều hoặc bị ngộ độc: gọi 115 hoặc đến bệnh viện gần nhất ngay, mang theo bao bì.**"

NO_GUIDANCE = (
    "Nguồn hiện có không có hướng dẫn riêng cho trường hợp này, nên không nêu cách tự xử trí tại nhà. "
    "Khi gọi 115 hoặc đến bệnh viện, hãy cho biết:\n"
    "- Tên thuốc hoặc chất đã uống, số lượng\n"
    "- Thời điểm uống\n"
    "- Tuổi, bệnh nền và biểu hiện hiện tại của người bệnh"
)

_POISONING = re.compile(r"""
    \b(?:
        (?:ngo|trung)\s+doc
        | qua\s+lieu
        | (?:uong|an|nuot)\s+nham
        | lo(?:\s+tay)?\s+(?:uong|an|nuot)
        | uong\s+qua\s+nhieu(?!\s+(?:
            (?:ca\s+phe|cafe|tra|sua)\b
            | nuoc\b(?:\s+(?:ngot|loc|co\s+ga|ep|trai\s+cay|cam|dua|mia|co|thi|moi|khi|trong|mot|hang)\b
                      | \s*(?:$|[^\w\s]))
        ))
        | gap\s+doi\s+lieu
        | poison(?:ing|ed)?
        | overdos(?:e[ds]?|ing)
        | swallowed | ingested | ingestion
        | double\s+dose
        | (?:accidentally|child|baby|toddler|kid|son|daughter)\s+(?:drank|ate|took)
        | (?:drank|ate|took)\s+too\s+(?:much|many)
    )\b
""", re.IGNORECASE | re.VERBOSE)


_POISONING_MENTION = re.compile(r"""
    \b(?:(?:poison|overdos|toxic|antidote)\w*|if\s+you\s+swallow|someone\s+swallows|high\s+doses?)\b
""", re.IGNORECASE | re.VERBOSE)
_GENERAL_POISONING_TITLES = {
    "poisoning", "first aid", "household products", "cleaning, disinfecting, and sanitizing",
}
_GENERIC_WORDS = set("""
    poison poisoning poisoned overdose overdosed toxic toxicity treatment symptom first aid emergency
    accidental accidentally took taken take ate drank swallowed ingested ingestion child children baby
    toddler adult pill tablet drug medicine medication dose double too much many high low safe use about
    disease disorder health what how and the for with from after danger risk effect vitamin supplement
""".split())
_WORD = re.compile(r"\b[a-z]{3,}\b")
_EXCESS_ALCOHOL = re.compile(r"""
    \b(?:uong\s+qua\s+nhieu\s+(?:ruou|bia)|drank\s+too\s+much\s+(?:alcohol|beer|wine))\b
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


def mentions_poisoning(*texts: str | None) -> bool:
    """Check English source text for signs that it covers poisoning or overdose."""
    return any(text and _POISONING_MENTION.search(text) for text in texts)


def _specific_words(text: str) -> set[str]:
    return {word.removesuffix("s") for word in _WORD.findall(text.lower())} - _GENERIC_WORDS


def covers_poisoning(title: str, search: str | None, *texts: str | None) -> bool:
    """Require a poisoning mention and a general article or a matching term in the title."""
    if not mentions_poisoning(title, *texts):
        return False
    title = re.sub(r"\s*\([^()]*\)\s*$", "", title).strip().lower()
    return title in _GENERAL_POISONING_TITLES or bool(_specific_words(title) & _specific_words(search or ""))


def is_excess_alcohol(text: str | None) -> bool:
    """Questions about drinking too much alcohol can be about long-term harm."""
    return bool(text and _EXCESS_ALCOHOL.search(strip_accents(text)))
