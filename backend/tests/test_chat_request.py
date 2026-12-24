import json

import pytest
import requests
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.routers import workspaces
from app.services import chat_agent, upstream

KEY = "sk-secret"
QUESTION = {"workspace_id": "w1", "message": "Cúm là gì?", "route": "chat"}


class FakeResponse:
    def __init__(self, status=200, lines=(), error=None):
        self.status_code, self.ok, self.lines, self.error = status, status < 400, lines, error

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        pass

    def iter_lines(self):
        yield from self.lines
        if self.error:
            raise self.error


def token(text):
    return b"data: " + json.dumps({"choices": [{"delta": {"content": text}}]}).encode()


@pytest.fixture
def quota(monkeypatch):
    """Replace the database; return the list of quota changes."""
    changes = []
    monkeypatch.setattr(settings, "API_KEY", "")
    monkeypatch.setattr(chat_agent, "OPENROUTER_API_KEY", KEY)
    monkeypatch.setattr(workspaces, "ensure_workspace", lambda workspace_id: {"system_prompt": ""})
    monkeypatch.setattr(workspaces, "take_chat_quota", lambda: changes.append(1))
    monkeypatch.setattr(workspaces, "return_chat_quota", lambda: changes.append(-1))
    monkeypatch.setattr(workspaces, "trace_request_duration", lambda *args: None)
    monkeypatch.setattr(chat_agent, "trace_token_usage", lambda *args, **kwargs: None)
    return changes


def answer_with(monkeypatch, result):
    def post(url, **kwargs):
        if isinstance(result, Exception):
            raise result
        return result
    monkeypatch.setattr(upstream.requests, "post", post)


def test_chat_request_limits_spending(monkeypatch):
    sent = {}
    monkeypatch.setattr(chat_agent, "post", lambda url, key, body, **kwargs: sent.update(body))
    chat_agent.ChatAgentService().request([{"role": "user", "content": "x"}])
    assert sent["max_tokens"] == chat_agent.CHAT_MAX_TOKENS > 0
    assert sent["reasoning"] == {"enabled": False}


def test_context_numbers_each_article_once():
    asthma = {"source": "knowledge", "source_id": "asthma", "title": "Asthma", "source_url": "https://example.org/a"}
    flu = {"source": "knowledge", "source_id": "flu", "title": "Flu", "source_url": None}
    fact = {"src": "flu", "relation": "has_symptom", "dst": "fever", "evidence": "Flu causes fever."}
    context, sources = chat_agent.build_context(
        [asthma | {"content": "one"}, asthma | {"content": "two"}], [flu | fact, asthma | fact])
    assert sources == [{"title": "Asthma", "source_url": "https://example.org/a"}, {"title": "Flu", "source_url": None}]
    assert "[1] Asthma\none" in context and "[1] Asthma\ntwo" in context
    assert '[2] flu | has_symptom | fever | "Flu causes fever."' in context
    assert chat_agent.build_context([], []) == ("", [])


def test_prompt_asks_for_citations_only_with_sources(monkeypatch):
    passage = {"source": "knowledge", "source_id": "flu", "title": "Flu", "source_url": None, "content": "text"}
    found = [passage]
    monkeypatch.setattr(chat_agent, "search_query", lambda *args: "flu")
    monkeypatch.setattr(chat_agent, "retrieve", lambda *args, **kwargs: (found, []))
    service = chat_agent.ChatAgentService()
    messages, sources = service.messages("w1", "", "Cúm là gì?", None, "hybrid", None)
    assert chat_agent.CITE_PROMPT in messages[0]["content"] and len(sources) == 1
    found.clear()
    messages, sources = service.messages("w1", "", "Cúm là gì?", None, "hybrid", None)
    assert chat_agent.NO_SOURCE_PROMPT in messages[0]["content"] and sources == []


@pytest.mark.parametrize("failure", [
    FakeResponse(401), FakeResponse(402), FakeResponse(429), FakeResponse(500),
    requests.ReadTimeout("read timed out"), requests.exceptions.InvalidHeader(f"Bearer {KEY}\n"),
    FakeResponse(lines=[b'data: {"error": {"code": 402, "message": "no credits"}, "choices": []}']),
])
def test_upstream_failure_is_clean_and_returns_the_question(monkeypatch, quota, caplog, failure):
    answer_with(monkeypatch, failure)
    client = TestClient(app)
    response = client.post("/api/v1/chat", json=QUESTION)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "upstream_error"
    stream = client.post("/api/v1/chat/stream", json=QUESTION).text
    assert "event: error" in stream and "event: done" not in stream
    assert KEY not in response.text + stream + caplog.text
    assert quota == [1, -1, 1, -1]


@pytest.mark.parametrize("dropped", [
    FakeResponse(lines=[token("Một")]),  # closed without [DONE]
    FakeResponse(lines=[token("Một")], error=requests.exceptions.ChunkedEncodingError("dropped")),
])
def test_dropped_stream_ends_with_an_error(monkeypatch, quota, dropped):
    answer_with(monkeypatch, dropped)
    stream = TestClient(app).post("/api/v1/chat/stream", json=QUESTION).text
    events = [line[7:] for line in stream.splitlines() if line.startswith("event: ")]
    assert events == ["purpose", "route", "sources", "token", "error"]
    assert quota == [1]  # part of the answer was paid for


def test_stream_that_only_sends_comments_is_stopped(monkeypatch, quota):
    def comments():
        while True:
            yield b": OPENROUTER PROCESSING"
    monkeypatch.setattr(chat_agent, "CHAT_DEADLINE", 0)
    answer_with(monkeypatch, FakeResponse(lines=comments()))
    assert TestClient(app).post("/api/v1/chat", json=QUESTION).status_code == 503


@pytest.mark.parametrize("url", ["javascript:alert(1)", "ftp://example.org", "https://a b"])
def test_source_url_must_be_http(monkeypatch, url):
    monkeypatch.setattr(settings, "API_KEY", "")
    body = {"type": "text", "title": "x", "content": "x", "source_url": url}
    assert TestClient(app).post("/api/v1/workspaces/w1/knowledge", json=body).status_code == 422
