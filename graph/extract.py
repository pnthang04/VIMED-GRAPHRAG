# Extraction format inspired by gfmrag/graph_index_construction/openie_extraction_instructions.py
# GFM-RAG commit c67c76e, Apache-2.0; see NOTICE.md.
import json
import logging
import os
import urllib.error
import urllib.request
from typing import Protocol

from graph.openie import LLMOPENIEModel
from graph.schema import Entity, Relation

logger = logging.getLogger(__name__)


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


def extract(llm: LLM, title: str, text: str):
    model = GraphExtractor(llm, title)
    for attempt in range(3):
        try:
            data = model(text)
            entities = {name: Entity(name, "other") for name in data["named_entities"]}
            relations = []
            for triple in data["triples"]:
                if triple["evidence_text"] not in text:
                    continue
                for name in (triple["subject"], triple["object"]):
                    if name not in entities:
                        entities[name] = Entity(name, "other")
                relations.append(Relation(entities[triple["subject"]], entities[triple["object"]],
                                          triple["predicate"], triple["evidence_text"]))
            return list(entities.values()), relations
        except (ValueError, TypeError, KeyError):
            if attempt == 2:
                logger.error("Invalid LLM response after three attempts")
                raise ValueError("Invalid LLM response after three attempts") from None
