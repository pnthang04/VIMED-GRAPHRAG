import json

import langsmith as sdk
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.routers import workspaces
from app.services import chat_agent, langsmith, query_rewrite, rag_service, upstream

KEY = "sk-secret"
PASSAGE = {"source": "knowledge", "source_id": "flu", "position": 0, "title": "Flu",
           "source_url": "https://medlineplus.gov/flu.html", "content": "Flu causes fever.", "score": 1.0}


class Response:
    ok, status_code = True, 200

    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def json(self):
        return self.body

    def iter_lines(self):
        yield b"data: " + json.dumps({"choices": [{"delta": {"content": "Có sốt [1]."}}]}).encode()
        yield b"data: " + json.dumps({"choices": [], "usage": {
            "prompt_tokens": 90, "completion_tokens": 10, "total_tokens": 100, "cost": 0.5}}).encode()
        yield b"data: [DONE]"


def ask(monkeypatch):
    """Ask one question with the database and the provider replaced; return the recorded chat usage."""
    usage = []
    monkeypatch.setattr(settings, "API_KEY", "")
    monkeypatch.setattr(settings, "DAILY_CHAT_LIMIT", 0)
    monkeypatch.setattr(settings, "CHAT_PER_MINUTE", 0)
    monkeypatch.setattr(settings, "DAILY_BUDGET_USD", 0)
    monkeypatch.setattr(workspaces, "ensure_workspace", lambda workspace_id: {"system_prompt": ""})
    monkeypatch.setattr(workspaces, "trace_request_duration", lambda *args: None)
    monkeypatch.setattr(chat_agent, "trace_token_usage", lambda *args, **kwargs: usage.append(args))
    monkeypatch.setattr(query_rewrite, "trace_token_usage", lambda *args, **kwargs: None)
    monkeypatch.setattr(query_rewrite, "OPENROUTER_API_KEY", KEY)
    monkeypatch.setattr(chat_agent, "OPENROUTER_API_KEY", KEY)
    monkeypatch.setattr(rag_service, "OPENROUTER_API_KEY", KEY)
    monkeypatch.setattr(rag_service, "embed_texts", lambda *args: [[1.0]])
    monkeypatch.setattr(rag_service, "execute", lambda *args: None)
    for name in ("_dense_faqs", "_sparse_faqs", "_sparse_chunks", "_graph_edges"):
        monkeypatch.setattr(rag_service, name, lambda *args: [])
    monkeypatch.setattr(rag_service, "_dense_chunks", lambda *args: [PASSAGE])
    monkeypatch.setattr(upstream.requests, "post", lambda url, **kwargs: Response(
        {"results": [{"index": 0, "relevance_score": 0.9}], "choices": [{"message": {"content": "flu symptoms"}}]}))
    stream = TestClient(app).post("/api/v1/chat/stream", json={"workspace_id": "w1", "message": "Cúm là gì?"}).text
    assert "event: done" in stream and "event: error" not in stream
    return usage


def test_chat_usage_is_recorded_without_tracing(monkeypatch):
    monkeypatch.setattr(langsmith, "API_KEY", "")
    monkeypatch.setattr(sdk, "trace", None)  # calling it would fail
    [(workspace, operation, _, usage)] = ask(monkeypatch)
    assert (workspace, operation, usage["cost"]) == ("w1", "chat", 0.5)


def test_one_question_is_one_trace_with_its_steps(monkeypatch):
    sent = []

    class Client:
        def create_run(self, **run):
            sent.append(run)

        def update_run(self, **run):
            next(item for item in sent if item["id"] == run["run_id"]).update(
                {key: value for key, value in run.items() if value is not None})

    client, real_trace = Client(), sdk.trace
    monkeypatch.setattr(langsmith, "API_KEY", "ls-secret")
    monkeypatch.setattr(sdk, "trace", lambda *args, **kwargs: real_trace(*args, client=client, **kwargs))
    with sdk.tracing_context(enabled=True):
        ask(monkeypatch)
    names = {run["id"]: run["name"] for run in sent}
    assert [(run["name"], names.get(run.get("parent_run_id"))) for run in sent] == [
        ("chat", None), ("rewrite", "chat"), ("retrieve", "chat"), ("rerank", "retrieve"), ("answer", "chat")]
    chat, rewrite, retrieve, _, answer = sent
    assert rewrite["outputs"] == {"query": "flu symptoms"} and retrieve["inputs"]["search"] == "flu symptoms"
    assert chat["outputs"] == {"answer": "Có sốt [1]."}
    assert retrieve["outputs"]["documents"][0]["metadata"]["source_id"] == "flu"
    assert answer["outputs"]["usage_metadata"]["total_tokens"] == 100
    assert KEY not in str(sent)
