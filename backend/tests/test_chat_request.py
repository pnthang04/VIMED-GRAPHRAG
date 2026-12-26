import asyncio
import json
from datetime import date

import pytest
import requests
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.models.schemas import ChatRequest
from app.routers import workspaces
from app.services import chat_agent, upstream
from app.services.dose_check import NOTICE
from app.services.emergency import ADVICE, NO_GUIDANCE

KEY = "sk-secret"
QUESTION = {"workspace_id": "w1", "message": "Cúm là gì?", "route": "chat"}


class FakeResponse:
    def __init__(self, status=200, lines=(), error=None):
        self.status_code, self.ok, self.lines, self.error = status, status < 400, lines, error
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.closed = True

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
    monkeypatch.setattr(settings, "DAILY_BUDGET_USD", 0)
    monkeypatch.setattr(settings, "CHAT_PER_MINUTE", 0)
    monkeypatch.setattr(chat_agent, "OPENROUTER_API_KEY", KEY)
    monkeypatch.setattr(workspaces, "ensure_workspace", lambda workspace_id: {"system_prompt": ""})

    def take():
        changes.append(1)
        return date(2026, 12, 27)

    monkeypatch.setattr(workspaces, "take_chat_quota", take)
    monkeypatch.setattr(workspaces, "return_chat_quota", lambda day, trace_id: changes.append(-1))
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
    monkeypatch.setattr(chat_agent, "search_query", lambda *args: ("amlodipine side effects", ()))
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
    label = {"source": "knowledge", "source_id": "label", "title": "Iron tablets FDA label",
             "source_url": None, "content": "label passage about overdose"}
    article = {"source": "knowledge", "source_id": "iron", "title": "Iron tablets",
               "source_url": None, "content": "patient article about iron poisoning"}
    fact = label | {"src": "iron", "relation": "example", "dst": "symptom", "evidence": "label fact about overdose",
                    "reverse": True}
    monkeypatch.setattr(chat_agent, "search_query", lambda *args: (search, ("iron tablets",)))

    def retrieve(*args, **kwargs):
        assert kwargs["terms"] == ("iron tablets",)
        return [label, article], [fact]

    monkeypatch.setattr(chat_agent, "retrieve", retrieve)

    messages, sources = chat_agent.ChatAgentService().messages("w1", "", question, None, "hybrid", None)
    system = messages[0]["content"]

    assert ("label passage" in system) == (not poisoning)
    assert ("label fact" in system) == (not poisoning)
    assert (chat_agent.REVERSE_PROMPT in system) == (not poisoning)
    assert ("Đã hiển thị lời khuyên gọi 115. Không lặp lại." in system) == poisoning
    assert [source["title"] for source in sources] == (
        ["Iron tablets"] if poisoning else ["Iron tablets FDA label", "Iron tablets"])
    number = 1 if poisoning else 2
    assert f"[{number}] Iron tablets\npatient article about iron poisoning" in system


@pytest.mark.parametrize("has_poisoning_sources", [True, False])
def test_blood_pressure_pill_overdose_filters_disease_sources(monkeypatch, has_poisoning_sources):
    hypertension = {"source": "knowledge", "source_id": "hypertension", "title": "High blood pressure",
                    "source_url": None, "content": "Too much salt raises blood pressure."}
    poisoning = hypertension | {"source_id": "poisoning", "title": "Poisoning", "content": "Patient article."}
    disease_fact = hypertension | {"src": "high blood pressure", "relation": "has_symptom",
                                  "dst": "headache", "evidence": "Disease warning signs.", "reverse": True}
    overdose_fact = poisoning | {"source_id": "guide", "title": "Blood Pressure Medications", "src": "medication",
                                  "relation": "example", "dst": "overdose", "evidence": "Relevant fact.", "reverse": True}
    heroin = poisoning | {"source_id": "heroin", "title": "Heroin", "content": "Heroin overdose."}
    cannabis = poisoning | {"source_id": "cannabis", "title": "Cannabis", "content": "Cannabis overdose."}
    heroin_fact = overdose_fact | {"source_id": "heroin", "title": "Heroin", "evidence": "Blood pressure effects."}
    passages, facts = [hypertension, heroin, cannabis], [disease_fact, heroin_fact]
    if has_poisoning_sources:
        passages.append(poisoning)
        facts.append(overdose_fact)
    monkeypatch.setattr(chat_agent, "search_query", lambda *args:
                        ("grandmother accidentally took 10 blood pressure pills emergency", ("overdose",)))
    monkeypatch.setattr(chat_agent, "retrieve", lambda *args, **kwargs: (passages, facts))
    service = chat_agent.ChatAgentService()
    sent = []

    def tokens(workspace_id, messages, trace_id, max_tokens):
        sent.extend(messages)
        return (text for text in ())

    monkeypatch.setattr(service, "tokens", tokens)
    question = "Bà tôi uống nhầm 10 viên thuốc huyết áp"
    events = list(service.stream_workspace_message("w1", "", message=question, route="hybrid"))
    messages, sources = service.messages("w1", "", question, None, "hybrid", None)
    assert events[0] == {"event": "sources", "sources": sources}
    assert sent == (messages if has_poisoning_sources else [])
    system = messages[0]["content"]

    assert "High blood pressure" not in system and "Too much salt" not in system
    assert "Disease warning signs." not in system
    assert "Heroin overdose." not in system and "Cannabis overdose." not in system
    assert "Blood pressure effects." not in system
    assert (chat_agent.REVERSE_PROMPT in system) == has_poisoning_sources
    assert ("Đã hiển thị lời khuyên gọi 115. Không lặp lại. "
            "Chỉ dùng nguồn nói về ngộ độc hoặc quá liều đúng chất được hỏi, "
            "không dùng nguồn về bệnh mà thuốc đó điều trị. Không tự thêm cách sơ cứu không có trong nguồn.") in system
    assert events[1] == {"event": "token", "token": ADVICE + "\n\n"}
    if has_poisoning_sources:
        assert events[0]["sources"] == [
            {"title": "Poisoning", "source_url": None}, {"title": "Blood Pressure Medications", "source_url": None},
        ]
        assert "[1] Poisoning\nPatient article." in system
        assert '[2] medication | example | overdose | "Relevant fact."' in system
    else:
        assert events[0]["sources"] == []
        assert chat_agent.NO_SOURCE_PROMPT in system
        assert events[2:] == [{"event": "token", "token": NO_GUIDANCE}]


@pytest.mark.parametrize(("question", "search", "keep_liver_article"), [
    ("Uống quá nhiều rượu có hại gì?", "alcohol overdose", True),
    ("Uống nhầm rượu methanol", "drank too much alcohol", False),
])
def test_alcohol_source_filter_exception(monkeypatch, question, search, keep_liver_article):
    liver = {"source": "knowledge", "source_id": "liver", "title": "Liver disease",
             "source_url": None, "content": "Long-term effects of drinking alcohol."}
    monkeypatch.setattr(chat_agent, "search_query", lambda *args: (search, ()))
    monkeypatch.setattr(chat_agent, "retrieve", lambda *args, **kwargs: ([liver], []))
    service = chat_agent.ChatAgentService()
    sent = []
    monkeypatch.setattr(service, "tokens", lambda *args: sent.extend(args[1]) or (text for text in ()))

    events = list(service.stream_workspace_message("w1", "", message=question, route="hybrid"))

    messages, _ = service.messages("w1", "", question, None, "hybrid", None)
    assert sent == (messages if keep_liver_article else [])
    assert ("Chỉ dùng nguồn nói về ngộ độc" in messages[0]["content"]) == (not keep_liver_article)
    expected = [{"title": "Liver disease", "source_url": None}] if keep_liver_article else []
    assert events == [
        {"event": "sources", "sources": expected},
        {"event": "token", "token": ADVICE + "\n\n"},
    ] + ([] if keep_liver_article else [{"event": "token", "token": NO_GUIDANCE}])


@pytest.mark.parametrize("route", ["auto", "chat", "faq", "knowledge", "web_search", "hybrid"])
def test_poisoning_without_sources_skips_the_answer_model(monkeypatch, route):
    monkeypatch.setattr(chat_agent, "search_query", lambda *args: ("iron tablet ingestion", ()))
    monkeypatch.setattr(chat_agent, "retrieve", lambda *args, **kwargs: ([], []))
    monkeypatch.setattr(chat_agent, "search_medical", lambda *args: [])
    service = chat_agent.ChatAgentService()
    monkeypatch.setattr(service, "tokens", lambda *args: pytest.fail("Answer model called without sources"))

    assert list(service.stream_workspace_message("w1", "", message="Tôi nuốt nhầm viên sắt", route=route)) == [
        {"event": "sources", "sources": []},
        {"event": "token", "token": ADVICE + "\n\n"},
        {"event": "token", "token": NO_GUIDANCE},
    ]


@pytest.mark.parametrize("route", ["auto", "faq", "knowledge", "web_search", "hybrid"])
def test_poisoning_advice_is_first_token_even_when_the_model_fails(monkeypatch, route):
    article = {"source": "knowledge", "source_id": "poisoning", "title": "Poisoning",
               "source_url": None, "content": "Patient article."}
    monkeypatch.setattr(chat_agent, "search_query", lambda *args: ("iron tablet ingestion", ()))
    monkeypatch.setattr(chat_agent, "retrieve", lambda *args, **kwargs: ([article], []))
    monkeypatch.setattr(chat_agent, "search_medical", lambda *args: [article])
    service = chat_agent.ChatAgentService()
    requests_to_model = []

    def fail(messages, max_tokens):
        requests_to_model.append(messages)
        raise upstream.UpstreamError("model failed")

    monkeypatch.setattr(service, "request", fail)
    events = service.stream_workspace_message("w1", "", message="Tôi nuốt nhầm viên sắt", route=route)
    assert next(events) == {"event": "sources", "sources": [{"title": "Poisoning", "source_url": None}]}
    assert next(events) == {"event": "token", "token": ADVICE + "\n\n"}
    assert requests_to_model == []

    with pytest.raises(upstream.UpstreamError, match="model failed"):
        next(events)
    assert len(requests_to_model) == 1
    assert "Đã hiển thị lời khuyên gọi 115. Không lặp lại." in requests_to_model[0][0]["content"]


def test_ordinary_question_streams_only_model_tokens(monkeypatch):
    service = chat_agent.ChatAgentService()
    answer = "Khó nuốt có nhiều nguyên nhân."
    monkeypatch.setattr(service, "tokens", lambda *args: (text for text in [answer]))

    assert list(service.stream_workspace_message("w1", "", message="Vì sao tôi khó nuốt?", route="chat")) == [
        {"event": "sources", "sources": []},
        {"event": "token", "token": answer},
    ]


def test_dose_filter_uses_bare_numbers_only_from_the_latest_user_message(monkeypatch):
    service = chat_agent.ChatAgentService()
    monkeypatch.setattr(chat_agent, "fetch_all", lambda *args: [{"role": "user", "content": "wellbutrin xl 300"}])
    current = "Bạn hỏi về Wellbutrin XL 150 mg."
    earlier = "Tin nhắn trước nói về Wellbutrin XL 300 mg."
    monkeypatch.setattr(service, "tokens", lambda *args: (text for text in [f"{current} {earlier}"]))

    events = list(service.stream_workspace_message("w1", "", message="wellbutrin xl 150",
                                                   conversation_id="c1", route="chat"))

    assert "".join(event["token"] for event in events if event["event"] == "token") == f"{current} {NOTICE}"


def test_excess_alcohol_without_sources_still_streams_the_model_answer(monkeypatch):
    service = chat_agent.ChatAgentService()
    answer = "Thông tin về tác hại của rượu."
    monkeypatch.setattr(service, "tokens", lambda *args: (text for text in [answer]))

    assert list(service.stream_workspace_message("w1", "", message="Uống quá nhiều rượu có hại gì?", route="chat")) == [
        {"event": "sources", "sources": []},
        {"event": "token", "token": ADVICE + "\n\n"},
        {"event": "token", "token": answer},
    ]


@pytest.mark.parametrize("stream", [False, True])
def test_poisoning_without_sources_saves_answer_and_tracks_request(monkeypatch, quota, stream):
    saved, durations, usage = [], [], []
    monkeypatch.setattr(chat_agent, "fetch_all", lambda *args: [])
    monkeypatch.setattr(workspaces.chat_service, "request", lambda *args: pytest.fail("Answer model called"))
    monkeypatch.setattr(workspaces, "save_chat_turn", lambda *args: saved.append(args))
    monkeypatch.setattr(workspaces, "trace_request_duration", lambda *args: durations.append(args))
    monkeypatch.setattr(chat_agent, "trace_token_usage", lambda *args, **kwargs: usage.append(args))
    question = QUESTION | {"message": "Bé uống nhầm thuốc", "conversation_id": "00000000-0000-0000-0000-000000000001"}
    answer = ADVICE + "\n\n" + NO_GUIDANCE

    path = "/api/v1/chat/stream" if stream else "/api/v1/chat"
    response = TestClient(app).post(path, json=question)
    assert response.status_code == 200
    if stream:
        events = [line[7:] for line in response.text.splitlines() if line.startswith("event: ")]
        assert events == ["purpose", "route", "sources", "token", "token", "done"]
        data = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        assert data[2] == {"sources": []}
        assert "".join(item["token"] for item in data[3:5]) == answer
    else:
        assert response.json()["answer"] == answer
        assert response.json()["sources"] == []
    assert saved == [("w1", question["conversation_id"], question["message"], answer)]
    assert quota == [1]
    assert usage == []
    assert len(durations) == 1 and durations[0][:2] == ("w1", "chat_request_total")


def test_allergy_filters_labels_and_appends_warning_to_saved_answer(monkeypatch, quota):
    label = {"source": "knowledge", "source_id": "label", "title": "Amoxicillin FDA label",
             "source_url": None, "content": "label passage"}
    article = label | {"source_id": "uti", "title": "Nhiễm trùng tiểu", "content": "patient article"}
    fact = label | {"src": "amoxicillin", "relation": "example", "dst": "uti", "evidence": "label fact", "reverse": True}
    older = {"role": "user", "content": "Tôi dị ứng penicillin"}
    recent = [{"role": "user", "content": "Tôi muốn hỏi về nhiễm trùng tiểu."},
              {"role": "assistant", "content": "Bạn có dị ứng sulfa không?"}] * 6
    monkeypatch.setattr(chat_agent, "fetch_all", lambda *args: [*reversed(recent), older])
    monkeypatch.setattr(chat_agent, "search_query", lambda *args: ("urinary infection", ("urinary infection",)))
    monkeypatch.setattr(chat_agent, "retrieve", lambda *args, **kwargs: ([label, article], [fact]))
    saved, sent = [], []

    def request(messages, max_tokens):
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
    assert chat_agent.REVERSE_PROMPT not in system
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
    assert quota == [1, -1, 1, -1]  # both failures before their first token check for recorded cost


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
    monkeypatch.setattr(settings, "DAILY_BUDGET_USD", 0)
    body = {"type": "text", "title": "x", "content": "x", "source_url": url}
    assert TestClient(app).post("/api/v1/workspaces/w1/knowledge", json=body).status_code == 422


@pytest.mark.parametrize("reported_cost", [None, 0, 0.001])
def test_closing_model_stream_records_usage_once_and_closes_response(monkeypatch, reported_cost):
    lines, recorded = [], []
    if reported_cost is not None:
        lines.append(b"data: " + json.dumps({"usage": {"cost": reported_cost}}).encode())
    response = FakeResponse(lines=[*lines, token("Một phần.")])
    answer_with(monkeypatch, response)
    monkeypatch.setattr(chat_agent, "trace_token_usage", lambda *args, **kwargs: recorded.append((args, kwargs)))
    model = chat_agent.ChatAgentService()
    tokens = model.tokens("w1", [{"role": "user", "content": "Cúm?"}], "trace", 200)
    assert next(tokens) == "Một phần."
    tokens.close()
    assert response.closed
    [((workspace, operation, _, usage), details)] = recorded
    assert workspace == "w1" and details["trace_id"] == "trace"
    if reported_cost is None:
        assert operation == "chat_estimate" and usage["cost"] > 0
        assert usage["completion_tokens"] >= 200
    else:
        assert operation == "chat" and usage["cost"] == reported_cost


def test_disconnect_during_send_closes_model_stream(monkeypatch, quota):
    response = FakeResponse(lines=[token("Có sốt. "), token("Có ho.")])
    answer_with(monkeypatch, response)
    recorded = []
    monkeypatch.setattr(chat_agent, "trace_token_usage", lambda *args, **kwargs: recorded.append(args))

    async def disconnect():
        stream = await workspaces.chat_stream(ChatRequest(**QUESTION))

        async def send(message):
            if message.get("body", b"").startswith(b"event: token"):
                raise OSError("client disconnected")

        with pytest.raises(OSError):
            await stream.stream_response(send)

    asyncio.run(disconnect())
    assert response.closed
    assert len(recorded) == 1 and recorded[0][1] == "chat_estimate"
    assert recorded[0][3]["cost"] > 0
    assert quota == [1]


@pytest.mark.parametrize(("route", "search", "with_source", "expected"), [
    ("hybrid", None, False, chat_agent.SMALL_TALK_PROMPT),
    ("hybrid", "flu", False, chat_agent.NO_SOURCE_PROMPT),
    ("hybrid", "flu", True, chat_agent.CITE_PROMPT),
    ("chat", None, False, chat_agent.HEALTH_ONLY_RULE),
])
def test_answer_payload_has_health_rule_and_short_limit_without_sources(monkeypatch, quota, route, search, with_source, expected):
    article = {"source": "knowledge", "source_id": "flu", "title": "Flu", "source_url": None, "content": "About flu."}
    sent = []
    monkeypatch.setattr(chat_agent, "search_query", lambda *args: (search, ()))
    monkeypatch.setattr(chat_agent, "retrieve", lambda *args, **kwargs: ([article] if with_source else [], []))

    def request(url, key, body, **kwargs):
        sent.append(body)
        return FakeResponse(lines=[token("Câu trả lời."), b"data: [DONE]"])

    monkeypatch.setattr(chat_agent, "post", request)
    workspaces.chat(ChatRequest(**(QUESTION | {"route": route})))
    [payload] = sent
    assert payload["max_tokens"] == (chat_agent.CHAT_MAX_TOKENS if with_source else 200)
    system = payload["messages"][0]["content"]
    assert expected in system and chat_agent.HEALTH_ONLY_RULE in system


def test_answer_history_keeps_the_newest_whole_messages():
    newest = {"role": "assistant", "content": "x" * 4000}
    previous = {"role": "user", "content": "y" * 2000}
    older = {"role": "user", "content": "z"}
    assert chat_agent.answer_history([newest, previous, older]) == [previous, newest]
    assert chat_agent.answer_history([newest, {**previous, "content": "y" * 2001}, older]) == [newest]
    assert chat_agent.answer_history([{"role": "assistant", "content": "x" * 6001}, older]) == [
        {"role": "assistant", "content": "x" * 6000},
    ]
    assert len(chat_agent.answer_history([older] * 13)) == 12
