"""Remove amounts of medicine that the sources do not state.

The prompt already forbids them, but a model can still write a dose from memory and cite an article for it.
"""
import re
from collections.abc import Iterable, Iterator

NOTICE = "(Đã bỏ một câu nêu liều lượng vì con số đó không có trong nguồn. Hãy hỏi bác sĩ hoặc dược sĩ.)"

NUMBER = r"\d+(?:[.,]\d+)*"
UNITS = ("mg|mcg|µg|g|kg|ml|iu|oz|milligrams?|micrograms?|grams?|milliliters?|units?|tablets?|pills?|capsules?|drops?|packets?|"
         "teaspoons?|tablespoons?|ounces?|miligam|microgam|gam|mililit|đơn vị|viên|giọt|gói|ống|thìa|muỗng")
AMOUNT = re.compile(rf"({NUMBER})(?:\s*(?:-|–|to|or|and|đến|tới|hoặc)\s*({NUMBER}))?[\s-]*(?:{UNITS})(?!\w)", re.IGNORECASE)
SENTENCE_END = re.compile(r"\n|[.!?](?=\s)")
WORDS = {word: str(number) for number, word in enumerate(
    "one two three four five six seven eight nine ten".split(), 1)}


def _value(number: str) -> float:
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", number):  # 2,300 and 2.300 are both two thousand three hundred
        return float(re.sub(r"[.,]", "", number))
    whole, *decimals = re.split(r"[.,]", number)
    return float(f"{whole}.{''.join(decimals) or 0}")


def amounts(text: str) -> set[float]:
    """The numbers in the text that count a unit of medicine."""
    text = re.sub(r"\b(" + "|".join(WORDS) + r")\b", lambda match: WORDS[match[1].lower()], text, flags=re.IGNORECASE)
    return {_value(number) for match in AMOUNT.finditer(text) for number in match.groups() if number}


def only_sourced_amounts(tokens: Iterable[str], source: str) -> Iterator[str]:
    """Pass an answer on sentence by sentence, replacing a sentence whose amount is not in the source."""
    known, noticed, pending = amounts(source), False, ""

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
            while end := SENTENCE_END.search(pending):
                sentence, pending = pending[:end.end()], pending[end.end():]
                if text := check(sentence):
                    yield text
    except Exception:  # the stream broke: show what arrived, then report it
        if pending:
            yield check(pending)
        raise
    if text := check(pending):
        yield text
