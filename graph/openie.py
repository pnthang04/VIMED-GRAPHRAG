# Adapted from GFM-RAG c67c76e, Apache-2.0:
# gfmrag/graph_index_construction/ner_model/llm_ner_model.py
# gfmrag/graph_index_construction/openie_model/llm_openie_model.py
# gfmrag/graph_index_construction/openie_model/base_model.py
# gfmrag/graph_index_construction/openie_extraction_instructions.py
# gfmrag/graph_index_construction/utils.py
import json
import re
from abc import ABC, abstractmethod


def extract_json_value(text):
    """Decode the first JSON object or array in the text (optionally inside a code fence).

    Only the first opening bracket is tried: if that value is truncated or invalid, raise
    instead of scanning into a nested object.
    """
    if not isinstance(text, str):
        raise ValueError("Expected JSON text")
    match = re.search(r"[\[{]", text)
    if match is None:
        raise ValueError("Expected JSON object or array")
    try:
        value, _ = json.JSONDecoder().raw_decode(text[match.start():])
    except json.JSONDecodeError as err:
        raise ValueError("Invalid or truncated JSON") from err
    if not isinstance(value, (dict, list)):
        raise ValueError("Expected JSON object or array")
    return value


def extract_json_dict(text):
    """Decode a JSON object, optionally surrounded by explanatory text."""
    value = extract_json_value(text)
    if not isinstance(value, dict):
        raise ValueError("Expected JSON object")
    return value


def processing_phrases(phrase):
    if not isinstance(phrase, str):
        raise ValueError("Entity must be a string")
    return re.sub(r"[^A-Za-z0-9 ]", " ", phrase.lower()).strip()


class BaseOPENIEModel(ABC):
    @abstractmethod
    def __call__(self, text: str) -> dict:
        """Extract a structured graph from a passage."""


class LLMOPENIEModel(BaseOPENIEModel):
    def __init__(self, llm, title=""):
        self.llm = llm
        self.title = title

    def ner(self, text):
        prompt = ("Extract named entities from the passage. Return JSON with named_entities "
                  "as an array of strings. " + json.dumps({"title": self.title, "passage": text}))
        data = extract_json_value(self.llm.complete(prompt))
        names = data.get("named_entities") if isinstance(data, dict) else data
        if not isinstance(names, list) or any(not isinstance(n, str) or not n.strip() for n in names):
            raise ValueError("Invalid named_entities")
        return list(dict.fromkeys(n for n in names if processing_phrases(n)))

    def __call__(self, text):
        names = self.ner(text)
        prompt = ("Construct an RDF graph from the passage and named entities. Resolve pronouns. "
                  "Return at most 30 JSON triples as an array of objects with subject, predicate, object, "
                  "and evidence_text (an exact nonempty substring of the passage). "
                  + json.dumps({"passage": text, "named_entities": names}))
        data = extract_json_value(self.llm.complete(prompt))
        triples = data.get("triples") if isinstance(data, dict) else data
        if not isinstance(triples, list):
            raise ValueError("Invalid triples")
        seen, unique = set(), []
        for triple in triples:
            # Drop malformed triples instead of rejecting the whole passage: greedy decoding
            # repeats the same output on retry, so one bad triple would fail every attempt.
            if (not isinstance(triple, dict)
                    or set(triple) != {"subject", "predicate", "object", "evidence_text"}
                    or any(not isinstance(v, str) or not v.strip() for v in triple.values())):
                continue
            key = tuple(triple[k] for k in ("subject", "predicate", "object", "evidence_text"))
            if key not in seen:
                seen.add(key)
                unique.append(triple)
        return {"named_entities": names, "triples": unique}
