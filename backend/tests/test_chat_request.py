from app.services import chat_agent


def test_chat_request_limits_spending(monkeypatch):
    sent = {}
    monkeypatch.setattr(chat_agent.requests, "post", lambda url, **kwargs: sent.update(kwargs["json"]))
    chat_agent.ChatAgentService().request([{"role": "user", "content": "x"}])
    assert sent["max_tokens"] == chat_agent.CHAT_MAX_TOKENS > 0
    assert sent["reasoning"] == {"enabled": False}
