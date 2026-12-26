"""Remove amounts absent from both the sources and the latest user message.

The prompt already forbids them, but a model can still write a dose from memory and cite an article for it.
"""
import re
from collections.abc import Iterable, Iterator

NOTICE = "(Đã bỏ một câu vì con số không có trong nguồn. Về liều thuốc, hãy hỏi bác sĩ hoặc dược sĩ.)"

NUMBER = r"\d+(?:[.,]\d+)*"
UNITS = (r"mg|mcg|µg|g|kg|ml|iu|i\.u\.|oz|milligrams?|micrograms?|grams?|milliliters?|"
         r"(?:(?:usp|international)\s+)?units?|tablets?|pills?|capsules?|drops?|packets?|teaspoons?|tablespoons?|ounces?|"
         "miligam|microgam|gam|mililit|đơn vị(?: quốc tế)?|viên|giọt|gói|ống|thìa|muỗng")
AMOUNT = re.compile(rf"({NUMBER})(?:\s*(?:-|–|to|or|and|đến|tới|hoặc)\s*({NUMBER}))?[\s-]*(?:{UNITS})(?!\w)", re.IGNORECASE)
# A strength typed without its unit ("wellbutrin xl 150"), but not an age, a duration or a count of times:
# "my child is 5 years old" must not let the model invent "5 ml".
BARE_NUMBER = re.compile(rf"(?<![\d.,])({NUMBER})(?!\d|[.,]\d|[\s-]*(?:tuổi|tuoi|t|tháng|thang|tuần|tuan|"
                         r"ngày|ngay|năm|nam|giờ|gio|tiếng|tieng|phút|phut|lần|lan|độ|do|cm|years?|yrs?|months?|weeks?|days?|hours?|minutes?|times?)(?!\w))",
                         re.IGNORECASE)
# A full stop in I.U. can also end a sentence. Wait for the next word before splitting.
SENTENCE_END = re.compile(r"\n|[!?](?=\s)|(?<!i\.u)\.(?=\s)|(?<=i\.u)\.(?=[^\S\n]+(\S))", re.IGNORECASE)
WORDS = {word: str(number) for number, word in enumerate(
    "one two three four five six seven eight nine ten".split(), 1)}


def _value(number: str) -> float:
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", number):  # 2,300 and 2.300 are both two thousand three hundred
        return float(re.sub(r"[.,]", "", number))
    whole, *decimals = re.split(r"[.,]", number)
    return float(f"{whole}.{''.join(decimals) or 0}")


def amounts(text: str) -> set[float]:
    """The numbers paired with a recognized unit."""
    text = re.sub(r"\b(" + "|".join(WORDS) + r")\b", lambda match: WORDS[match[1].lower()], text, flags=re.IGNORECASE)
    return {_value(number) for match in AMOUNT.finditer(text) for number in match.groups() if number}


def only_sourced_amounts(tokens: Iterable[str], source: str, *, user_message: str = "") -> Iterator[str]:
    """Pass on sentences whose amounts are supported by the sources or the latest user message."""
    known, noticed, pending = amounts(source), False, ""
    known.update(_value(number) for number in BARE_NUMBER.findall(user_message))

    def check(sentence):
        nonlocal noticed
        if amounts(sentence) <= known:
            return sentence
        body = sentence.strip()
        notice, noticed = "" if noticed else NOTICE, True
        return sentence.replace(body, notice)

    try:
        for token in tokens:
            pending += token
            start = 0
            for end in SENTENCE_END.finditer(pending):
                if end[1] and not end[1].isupper():
                    continue
                if text := check(pending[start:end.end()]):
                    yield text
                start = end.end()
            pending = pending[start:]
    except Exception:  # the stream broke: show what arrived, then report it
        if pending:
            yield check(pending)
        raise
    if text := check(pending):
        yield text
