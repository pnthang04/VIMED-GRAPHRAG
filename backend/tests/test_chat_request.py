import json

import pytest
import requests
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.models.schemas import ChatRequest
from app.routers import workspaces
from app.services import chat_agent, upstream
from app.services.emergency import ADVICE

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
    passage = {"source": "knowledge", "source_id": "amlodipine", "title": "Amlodipine FDA label",
               "source_url": None, "content": "text"}
    found = [passage]
    monkeypatch.setattr(chat_agent, "search_query", lambda *args: "amlodipine side effects")
    monkeypatch.setattr(chat_agent, "retrieve", lambda *args, **kwargs: (found, []))
    service = chat_agent.ChatAgentService()
    question = "Norvasc có tác dụng phụ gì?"
    grounding_rule = "Chỉ nêu thông tin y khoa có trong nguồn, không bổ sung từ kiến thức riêng dù biết là đúng."
    unsupported_rule = "không tự trả lời có hoặc không, không khẳng định là an toàn"
    messages, sources = service.messages("w1", "", question, None, "hybrid", None)
    assert chat_agent.CITE_PROMPT in messages[0]["content"] and len(sources) == 1
    assert grounding_rule in messages[0]["content"]
    assert unsupported_rule in messages[0]["content"]
    assert "Không nêu số điện thoại nước ngoài" in messages[0]["content"]
    assert "để trả lời về thuốc khác hoặc chất khác" in messages[0]["content"]
    assert "Tên hoạt chất và tên thương mại của cùng một thuốc\nđược tính là một." in messages[0]["content"]
    assert "[1] Amlodipine FDA label\ntext" in messages[0]["content"]
    found.clear()
    messages, sources = service.messages("w1", "", question, None, "hybrid", None)
    assert chat_agent.NO_SOURCE_PROMPT in messages[0]["content"] and sources == []
    assert unsupported_rule in messages[0]["content"]


@pytest.mark.parametrize(("question", "search", "poisoning"), [
    ("Uống quá nhiều viên sắt", "iron tablets", True),
    ("Bây giờ phải làm sao?", "iron tablet overdose", True),
    ("Tác dụng phụ của viên sắt là gì?", "iron tablet side effects", False),
])
def test_filters_fda_labels_only_for_poisoning(monkeypatch, question, search, poisoning):
    label = {"source": "knowledge", "source_id": "label", "title": "Example FDA label",
             "source_url": None, "content": "label passage"}
    article = {"source": "knowledge", "source_id": "iron", "title": "Iron tablets",
               "source_url": None, "content": "patient article"}
    fact = label | {"src": "iron", "relation": "example", "dst": "symptom", "evidence": "label fact"}
    monkeypatch.setattr(chat_agent, "search_query", lambda *args: search)
    monkeypatch.setattr(chat_agent, "retrieve", lambda *args, **kwargs: ([label, article], [fact]))

    messages, sources = chat_agent.ChatAgentService().messages("w1", "", question, None, "hybrid", None)
    system = messages[0]["content"]

    assert ("label passage" in system) == (not poisoning)
    assert ("label fact" in system) == (not poisoning)
    assert ("Đã hiển thị lời khuyên gọi 115. Không lặp lại." in system) == poisoning
    assert [source["title"] for source in sources] == (
        ["Iron tablets"] if poisoning else ["Example FDA label", "Iron tablets"])
    number = 1 if poisoning else 2
    assert f"[{number}] Iron tablets\npatient article" in system


@pytest.mark.parametrize("route", ["auto", "chat", "faq", "knowledge", "web_search", "hybrid"])
def test_poisoning_advice_is_first_token_even_when_the_model_fails(monkeypatch, route):
    monkeypatch.setattr(chat_agent, "search_query", lambda *args: "iron tablet ingestion")
    monkeypatch.setattr(chat_agent, "retrieve", lambda *args, **kwargs: ([], []))
    monkeypatch.setattr(chat_agent, "search_medical", lambda *args: [])
    service = chat_agent.ChatAgentService()
    requests_to_model = []

    def fail(messages):
        requests_to_model.append(messages)
        raise upstream.UpstreamError("model failed")

    monkeypatch.setattr(service, "request", fail)
    events = service.stream_workspace_message("w1", "", message="Tôi nuốt nhầm viên sắt", route=route)
    assert next(events) == {"event": "sources", "sources": []}
    assert next(events) == {"event": "token", "token": ADVICE + "\n\n"}
    assert requests_to_model == []

    with pytest.raises(upstream.UpstreamError, match="model failed"):
        next(events)
    assert len(requests_to_model) == 1
    assert "Đã hiển thị lời khuyên gọi 115. Không lặp lại." in requests_to_model[0][0]["content"]


def test_ordinary_question_streams_only_model_tokens(monkeypatch):
    service = chat_agent.ChatAgentService()
    answer = "Khó nuốt có nhiều nguyên nhân."
    monkeypatch.setattr(service, "tokens", lambda *args: iter([answer]))

    assert list(service.stream_workspace_message("w1", "", message="Vì sao tôi khó nuốt?", route="chat")) == [
        {"event": "sources", "sources": []},
        {"event": "token", "token": answer},
    ]


def test_allergy_filters_labels_and_appends_warning_to_saved_answer(monkeypatch, quota):
    label = {"source": "knowledge", "source_id": "label", "title": "Amoxicillin FDA label",
             "source_url": None, "content": "label passage"}
    article = label | {"source_id": "uti", "title": "Nhiễm trùng tiểu", "content": "patient article"}
    fact = label | {"src": "amoxicillin", "relation": "example", "dst": "uti", "evidence": "label fact"}
    older = {"role": "user", "content": "Tôi dị ứng penicillin"}
    recent = [{"role": "user", "content": "Tôi muốn hỏi về nhiễm trùng tiểu."},
              {"role": "assistant", "content": "Bạn có dị ứng sulfa không?"}] * 6
    monkeypatch.setattr(chat_agent, "fetch_all", lambda *args: [*reversed(recent), older])
    monkeypatch.setattr(chat_agent, "search_query", lambda *args: "urinary infection")
    monkeypatch.setattr(chat_agent, "retrieve", lambda *args, **kwargs: ([label, article], [fact]))
    saved, sent = [], []

    def request(messages):
        sent.extend(messages)
        return FakeResponse(lines=[
            token("Câu trả lời nhắc đến amoxi"),
            token("cillin. "),
            token("Cefazolin 731 mg."),
            b"data: [DONE]",
        ])

    monkeypatch.setattr(workspaces.chat_service, "request", request)
    monkeypatch.setattr(workspaces, "save_chat_turn", lambda *args: saved.append(args))
    question = QUESTION | {"message": "Còn thuốc nào khác?", "route": "hybrid",
                           "conversation_id": "00000000-0000-0000-0000-000000000001"}
    response = workspaces.chat(ChatRequest(**question))
    system = sent[0]["content"]
    assert sent[1:-1] == recent
    assert "Người dùng cần tránh nhóm penicillin." in system
    assert "Amoxicillin FDA label" not in system and "label passage" not in system and "label fact" not in system
    assert response["sources"] == [{"title": "Nhiễm trùng tiểu", "source_url": None}]
    answer = response["answer"]
    warning = ("\n\n**Lưu ý: amoxicillin cùng nhóm hoặc có thể dị ứng chéo với thuốc bạn cần tránh. "
               "Không tự dùng, hãy hỏi bác sĩ hoặc dược sĩ.**")
    assert answer.endswith(warning) and "amoxicillin" in answer.removesuffix(warning)
    assert "Cefazolin" not in answer
    assert saved == [("w1", question["conversation_id"], question["message"], answer)]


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
