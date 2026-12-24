# Adapted from GFM-RAG c67c76e, Apache-2.0:
# gfmrag/graph_index_construction/ner_model/llm_ner_model.py
# gfmrag/graph_index_construction/openie_model/llm_openie_model.py
# gfmrag/graph_index_construction/openie_model/base_model.py
# gfmrag/graph_index_construction/openie_extraction_instructions.py
# gfmrag/graph_index_construction/utils.py
import json
import re
from abc import ABC, abstractmethod

from graph.schema import IMPLIED_TYPE, OBJECT_TYPES, RELATIONS, SUBJECT_TYPES, TYPES

# organisations are sources of the article, not medical entities
ORGANISATION = re.compile(r"\b(institutes?|NIH|NIDDK|library of medicine|centers for disease)\b", re.I)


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


def split_passage(text, limit=1500):
    """Split a long passage at its question headings, then at sentence ends, into parts of about limit characters.

    One prompt returns at most 30 triples, so long articles lose facts when sent whole.
    """
    parts = []
    for section in re.split(r"(?<=\S) (?=(?:What|How|Who|Why|When|Can|Is|Are|Do|Does|Should)\b[^.?!]{5,150}\?)", text):
        for sentence in [section] if len(section) <= limit else re.split(r"(?<=[.?!]) ", section):
            if parts and len(parts[-1]) + 1 + len(sentence) <= limit:
                parts[-1] += " " + sentence
            else:
                parts.append(sentence)
    return parts


class BaseOPENIEModel(ABC):
    @abstractmethod
    def __call__(self, text: str) -> dict:
        """Extract a structured graph from a passage."""


class LLMOPENIEModel(BaseOPENIEModel):
    def __init__(self, llm, title=""):
        self.llm = llm
        self.title = title

    def ner(self, text):
        """Return {name: type} for the medical entities that literally appear in the title or text."""
        prompt = ("Extract the medical entities from the passage. Include only diseases, symptoms, causes "
                  "and risk factors, tests, treatments, drug classes, complications and body parts. Each name "
                  "is a short noun phrase copied from the passage. Exclude organizations, people, ages, verbs "
                  "and adjectives on their own. Return JSON with named_entities as an array of objects with "
                  "name and type, where type is one of: " + ", ".join(sorted(TYPES)) + ". "
                  + json.dumps({"title": self.title, "passage": text}))
        # One entity written as {"X", "type": ...} or {"X", "name": "X", ...} would invalidate the whole list.
        answer = re.sub(r'\{\s*("(?:[^"\\]|\\.)*")\s*,\s*"type"', r'{"name": \1, "type"',
                        self.llm.complete(prompt))
        answer = re.sub(r'\{\s*"(?:[^"\\]|\\.)*"\s*,\s*"name"', '{"name"', answer)
        data = extract_json_value(answer)
        items = data.get("named_entities") if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise ValueError("Invalid named_entities")
        source = (self.title + "\n" + text).lower()
        entities, seen = {}, set()
        for item in items:
            name, kind = (item.get("name"), item.get("type")) if isinstance(item, dict) else (item, "other")
            if not isinstance(name, str) or not processing_phrases(name):
                continue
            name = name.strip()
            if name.lower() in seen or name.lower() not in source or ORGANISATION.search(name):
                continue
            seen.add(name.lower())
            entities[name] = kind if kind in TYPES else "other"
        if items and not entities:
            raise ValueError("Invalid named_entities")
        return entities

    def __call__(self, text):
        entities = self.ner(text)
        prompt = ("Build a medical knowledge graph from the passage. Resolve pronouns. Return at most 30 "
                  "JSON triples as an array of objects with subject, predicate, object, and evidence_text "
                  "(an exact nonempty substring of the passage). subject and object must be copied from the "
                  "entity list. predicate must be one of these (direction in brackets): "
                  + "; ".join(f"{k} [{v}]" for k, v in RELATIONS.items()) + ". "
                  "Skip any fact that fits none of them. "
                  + json.dumps({"title": self.title, "passage": text, "entities": list(entities)}))
        data = extract_json_value(self.llm.complete(prompt))
        triples = data.get("triples") if isinstance(data, dict) else data
        if not isinstance(triples, list):
            raise ValueError("Invalid triples")
        names = {name.lower(): name for name in entities}
        # NER often omits the article's own topic, which is the subject of most triples. Accept the
        # title as a subject, and list it as an entity only if a kept triple uses it.
        topic, types = self.title.strip(), dict(entities)
        if topic and topic.lower() not in names and not ORGANISATION.search(topic):
            names[topic.lower()], types[topic] = topic, "other"
        source = (self.title + "\n" + text).lower()
        seen, unique = set(), []
        for triple in triples:
            # Drop malformed or off-schema triples instead of rejecting the whole passage: greedy
            # decoding repeats the same output on retry, so one bad triple would fail every attempt.
            if (not isinstance(triple, dict)
                    or set(triple) != {"subject", "predicate", "object", "evidence_text"}
                    or any(not isinstance(v, str) or not v.strip() for v in triple.values())):
                continue
            subject = names.get(triple["subject"].strip().lower())
            obj = names.get(triple["object"].strip().lower())
            if obj is None and triple["predicate"] in RELATIONS:
                # NER missed it: accept the object if the passage has it as whole words
                name = triple["object"].strip()
                if (re.search(r"(?<!\w)" + re.escape(name.lower()) + r"(?!\w)", source)
                        and processing_phrases(name) and not ORGANISATION.search(name)):
                    obj = name
            key = (subject, triple["predicate"], obj)
            if triple["predicate"] not in RELATIONS or not subject or not obj or subject == obj or key in seen:
                continue
            kind = types.get(obj, IMPLIED_TYPE[triple["predicate"]])
            if types[subject] not in SUBJECT_TYPES or kind not in OBJECT_TYPES[triple["predicate"]]:
                continue
            seen.add(key)
            unique.append(dict(triple, subject=subject, object=obj))
            names[obj.lower()], types[obj] = obj, kind
            entities.update({subject: types[subject], obj: kind})
        return {"named_entities": entities, "triples": unique}
