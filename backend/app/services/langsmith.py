"""Optional LangSmith traces, off unless LANGSMITH_API_KEY is set.

A trace holds the question, the passages found and the answer. The SDK sends it from a background thread,
so a slow or broken LangSmith does not delay an answer.
"""
import os
from contextlib import nullcontext

from app.config import settings

API_KEY = settings.LANGSMITH_API_KEY.strip()
if API_KEY:  # the SDK reads its settings from the environment
    os.environ |= {"LANGSMITH_API_KEY": API_KEY, "LANGSMITH_TRACING": "true",
                   "LANGSMITH_PROJECT": settings.LANGSMITH_PROJECT}


def span(name: str, run_type: str = "chain", inputs: dict | None = None, metadata: dict | None = None):
    """Trace a block, inside the current trace if there is one. Yields None when tracing is off."""
    if not API_KEY:
        return nullcontext()
    from langsmith import trace  # imported only when used, to save memory on a small server
    return trace(name, run_type, inputs=inputs, metadata=metadata)
