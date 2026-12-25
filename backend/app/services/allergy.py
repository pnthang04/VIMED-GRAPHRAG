"""Keep drugs the user needs to avoid out of label context and flag them in answers."""
import re
import unicodedata
from collections.abc import Iterator

from app.services.emergency import strip_accents

_FAMILIES = {
    "penicillin": r"[a-z]*cill?ins?|augmentin|amoxiclav|clavulanate?|clavulanic\s+acid",
    "cephalosporin": r"(?:cef|ceph)[a-z]*",
    "nsaid": (
        r"aspirin|ibuprofen|naproxen|diclofenac|ketorolac|etodolac|fenoprofen|ketoprofen|flurbiprofen|"
        r"indomethacin|meloxicam|piroxicam|nabumetone|sulindac|oxaprozin|diflunisal|mefenamic|celecoxib|"
        r"nsaids?|chong\s+viem\s+khong\s+steroid"
    ),
    "sulfonamide": (
        r"sulfamethoxazole|sulfadiazine|sulfacetamide|sulfasalazine|co-?trimoxazole|bactrim|"
        r"sulfa|sulfamid|sulfonamides?"
    ),
}
_CROSS_REACTIONS = {"penicillin": "cephalosporin", "cephalosporin": "penicillin"}
_DRUG = re.compile(r"\b(?:" + "|".join(f"(?P<{family}>{names})" for family, names in _FAMILIES.items()) + r")\b")
_AVOID = re.compile(r"""
    \b(?:
        di\s+ung | man\s+cam | soc\s+phan\s+ve
        | (?<!ben\s)ngoai(?!\s+(?:da|ra|khoa|tru|hoi|vi)\b) | tranh(?!\s+thai\b)
        | khong\s+(?:(?:dung|uong)\s+duoc|duoc\s+(?:dung|uong))
        | allergic | allergy | other\s+than | besides | except | cannot\s+take | can['’]t\s+take | avoid
    )\b
""", re.VERBOSE)
# "nhóm penicillin" names a family, it does not suggest a drug.
_FAMILY_NAME = re.compile(r"\bnhom\s+(?:thuoc\s+|khang\s+sinh\s+)?[a-z]+")
# With accents, trừ and trữ have different meanings.
_EXCEPT_VI = re.compile(r"\b(?:tru|trừ)\b", re.IGNORECASE)


def families_to_avoid(*user_messages: str) -> set[str]:
    """Require both an avoidance phrase and a family name in the same user message."""
    families = set()
    for message in user_messages:
        text = strip_accents(message).casefold()
        if _AVOID.search(text) or _EXCEPT_VI.search(unicodedata.normalize("NFC", message)):
            families.update(match.lastgroup for match in _DRUG.finditer(text))
    return families


def _drug_matches(text: str) -> Iterator[tuple[str, str]]:
    for match in _DRUG.finditer(strip_accents(text).casefold()):
        yield " ".join(match[0].split()), match.lastgroup


def _blocked_names(text: str, families: set[str], current_message: str) -> list[str]:
    blocked = families | {_CROSS_REACTIONS[family] for family in families if family in _CROSS_REACTIONS}
    asked = {name for name, _ in _drug_matches(current_message)}
    return list(dict.fromkeys(name for name, family in _drug_matches(text) if family in blocked and name not in asked))


def names_blocked_drug(title: str, families: set[str], current_message: str) -> bool:
    """Keep labels for drugs explicitly named in the current question."""
    return bool(_blocked_names(title, families, current_message))


def allergy_warning(answer: str, families: set[str], current_message: str) -> str | None:
    named = _FAMILY_NAME.sub(" ", strip_accents(answer).casefold())
    names = _blocked_names(named, families, current_message)
    if names:
        return (f"**Lưu ý: {', '.join(names)} cùng nhóm hoặc có thể dị ứng chéo với thuốc bạn cần tránh. "
                "Không tự dùng, hãy hỏi bác sĩ hoặc dược sĩ.**")
    return None
