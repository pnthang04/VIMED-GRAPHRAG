# Extraction format inspired by gfmrag/graph_index_construction/openie_extraction_instructions.py
# GFM-RAG commit c67c76e, Apache-2.0; see NOTICE.md.
import json
import logging
import os
import urllib.error
import urllib.request
from typing import Protocol

from graph.schema import parse_graph

logger = logging.getLogger(__name__)


class LLM(Protocol):
    def complete(self, prompt: str) -> str: ...


class OpenAICompatible:
    def __init__(self, model: str):
        self.model = model
        self.base_url = os.environ["OPENROUTER_BASE_URL"].rstrip("/")
        self.api_key = os.environ["OPENROUTER_API_KEY"]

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


def extract(llm: LLM, title: str, text: str):
    prompt = ("Extract entities and supported relations from the document below. Return only JSON: "
              '{"entities":[{"name":"...","type":"disease|symptom|risk_factor|test|drug_class|complication|body_part|other"}],'
              '"relations":[{"src":0,"dst":1,"relation":"...","evidence_text":"exact quote"}]}. '
              "src and dst are zero-based entity indices. Evidence must be an exact substring of the document. "
              + json.dumps({"title": title, "text": text}, ensure_ascii=False))
    for attempt in range(3):
        try:
            entities, relations = parse_graph(json.loads(llm.complete(prompt)))
            if any(r.evidence_text not in text for r in relations):
                raise ValueError("Evidence is not in document")
            return entities, relations
        except (ValueError, TypeError, KeyError):
            if attempt == 2:
                logger.error("Invalid LLM response after three attempts")
                raise ValueError("Invalid LLM response after three attempts") from None
