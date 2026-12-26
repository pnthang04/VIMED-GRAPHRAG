import pytest

from app.services import chat_agent, query_rewrite
from app.services.upstream import UpstreamError


@pytest.fixture
def model(monkeypatch):
    """Let a test set the model's reply; return the requests it received."""
    sent = []

    def reply(content):
        def post_json(url, key, body, timeout):
            sent.append(body["messages"][1]["content"])
            if isinstance(content, Exception):
                raise content
            return {"choices": [{"message": {"content": content}}]}
        monkeypatch.setattr(query_rewrite, "post_json", post_json)
        return sent
    monkeypatch.setattr(query_rewrite, "trace_token_usage", lambda *args, **kwargs: None)
    return reply


def test_follow_up_is_sent_with_the_earlier_messages(model):
    sent = model('"asthma treatment"')
    history = [{"role": "user", "content": "Hen suyễn là gì?"}, {"role": "assistant", "content": "x" * 1000}]
    assert query_rewrite.search_query("w1", "Điều trị thế nào?", history) == ("asthma treatment", ())
    assert "Hen suyễn là gì?" in sent[0] and "Điều trị thế nào?" in sent[0] and len(sent[0]) < 500


@pytest.mark.parametrize("reply, expected", [
    ("NONE", None), ("None.\nLIST: fever", None), ("", "Cúm là gì?"), (None, "Cúm là gì?"),
    ("LIST: fever", "Cúm là gì?"), (UpstreamError("busy"), "Cúm là gì?")])
def test_query_when_nothing_to_look_up_or_the_call_fails(model, reply, expected):
    model(reply)
    assert query_rewrite.search_query("w1", "Cúm là gì?") == (expected, ())


@pytest.mark.parametrize("line, terms", [
    ("LIST: night sweats", ("night sweats",)),
    ("LIST: fever; rash; joint pain ", ("fever", "rash", "joint pain")),
    ("LIST: fever; FEVER; fever", ("fever",)),
    ("LIST fever", ()),
    ("LIST:", ()),
    ("LIST: fever;; rash", ()),
    ("LIST: fever, rash", ()),
    ("LIST: fever; rash; fatigue; nausea; cough; headache", ()),
    ("LIST: " + "a" * 61, ()),
    ("LIST: " + "; ".join(["a" * 60] * 5), ()),
    ("LIST: fever\nextra line", ()),
])
def test_list_terms(model, line, terms):
    sent = model('"conditions with symptoms"\r\n' + line)
    assert query_rewrite.search_query("w1", "question") == ("conditions with symptoms", terms)
    assert len(sent) == 1


def test_query_stays_within_fifteen_words(model):
    model("word " * 15 + "extra\nLIST: cough")
    assert query_rewrite.search_query("w1", "question") == (" ".join(["word"] * 15), ("cough",))


def test_small_talk_is_answered_without_searching(monkeypatch):
    monkeypatch.setattr(chat_agent, "search_query", lambda *args: (None, ()))
    monkeypatch.setattr(chat_agent, "retrieve", None)  # calling it would fail
    messages, sources = chat_agent.ChatAgentService().messages("w1", "", "Xin chào", None, "hybrid", None)
    assert chat_agent.SMALL_TALK_PROMPT in messages[0]["content"] and sources == []


def test_rewritten_query_is_used_and_history_stays_in_order(monkeypatch):
    seen = {}
    rows = [{"role": "assistant", "content": "second"}, {"role": "user", "content": "first"}]  # newest first
    monkeypatch.setattr(chat_agent, "fetch_all", lambda *args: rows)
    monkeypatch.setattr(chat_agent, "search_query", lambda *args: ("asthma treatment", ()))
    monkeypatch.setattr(chat_agent, "retrieve", lambda *args, **kwargs: seen.update(kwargs) or ([], []))
    messages, _ = chat_agent.ChatAgentService().messages("w1", "", "Điều trị thế nào?", "c1", "hybrid", None)
    assert seen["search"] == "asthma treatment"
    assert [item["content"] for item in messages[1:]] == ["first", "second", "Điều trị thế nào?"]
