# Extraction format inspired by gfmrag/graph_index_construction/openie_extraction_instructions.py
# GFM-RAG commit c67c76e, Apache-2.0; see NOTICE.md.
import json
import logging
import os
import urllib.error
import urllib.request
from typing import Protocol

from graph.openie import LLMOPENIEModel, split_passage
from graph.schema import Entity, Relation

logger = logging.getLogger(__name__)
MAX_SPAN = 1000  # longest evidence, in characters, rebuilt from a shortened quote


class LLM(Protocol):
    def complete(self, prompt: str) -> str: ...


class OpenAICompatible:
    def __init__(self, model: str):
        self.model = model
        self.base_url = (os.environ.get("OPENAI_BASE_URL") or os.environ["OPENROUTER_BASE_URL"]).rstrip("/")
        self.api_key = os.environ.get("OPENAI_API_KEY") or os.environ["OPENROUTER_API_KEY"]

    def complete(self, prompt: str) -> str:
        payload = json.dumps({"model": self.model, "messages": [{"role": "user", "content": prompt}]}).encode()
        request = urllib.request.Request(
            self.base_url + "/chat/completions", data=payload,
            headers={"Authorization": "Bearer " + self.api_key, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"LLM HTTP error: {exc.code}") from None


class GraphExtractor(LLMOPENIEModel):
    pass


def locate_evidence(evidence, text):
    """Return the exact passage span behind the evidence, or None.

    Models shorten lists ("Symptoms include: ... Dizziness"). Such evidence is accepted when it splits
    at a word boundary into two exact parts that occur in this order within MAX_SPAN characters; the
    result is the real text from one to the other, so it is always a substring of the passage.
    """
    if evidence in text:
        return evidence
    for cut in range(len(evidence) - 1, 0, -1):
        if evidence[cut - 1].isalnum() and evidence[cut].isalnum():
            continue
        head, tail = evidence[:cut].rstrip(" .\u2026"), evidence[cut:].lstrip(" .\u2026")
        start = text.find(head) if head and tail else -1
        end = text.find(tail, start + len(head)) if start >= 0 else -1
        if end >= 0:
            start = text.rfind(head, start, end)  # nearest lead-in before the tail
            if len(head) >= 8 and end + len(tail) - start <= MAX_SPAN:
                return text[start:end + len(tail)]
    return None


def extract(llm: LLM, title: str, text: str):
    """Extract each part of the article and merge the parts, ignoring case in names."""
    entities, relations = {}, {}
    for part in split_passage(text):
        found, links = extract_part(llm, title, part)
        for entity in found:
            entities.setdefault(entity.name.lower(), entity)
        for link in links:
            src, dst = entities[link.src.name.lower()], entities[link.dst.name.lower()]
            relations.setdefault((src, link.relation, dst), Relation(src, dst, link.relation, link.evidence_text))
    return list(entities.values()), list(relations.values())


def extract_part(llm: LLM, title: str, text: str):
    model = GraphExtractor(llm, title)
    for attempt in range(3):
        try:
            data = model(text)
            entities = {name: Entity(name, kind) for name, kind in data["named_entities"].items()}
            relations = []
            for triple in data["triples"]:
                evidence = locate_evidence(triple["evidence_text"], text)
                if evidence is None:
                    continue
                relations.append(Relation(entities[triple["subject"]], entities[triple["object"]],
                                          triple["predicate"], evidence))
            return list(entities.values()), relations
        except (ValueError, TypeError, KeyError):
            if attempt == 2:
                logger.error("Invalid LLM response after three attempts")
                raise ValueError("Invalid LLM response after three attempts") from None
