from collections import deque
from datetime import UTC, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import CHAT_MAX_TOKENS, settings
from app.main import app
from app.models.schemas import (
    ChatRequest, ConversationMessageInput, FAQBatchInput, FAQInput, KnowledgeTextInput,
    KnowledgeTextUpdate, RetrieveRequest, WorkspaceConfigUpdate,
)
from app.routers import workspaces
from app.services.chat_agent import estimate_chat_usage
from app.services.workspace_service import parse_faq_table


@pytest.mark.parametrize(("guard", "routes"), [
    (workspaces.check_chat_limits, {
        ("POST", "/chat"),
        ("POST", "/chat/stream"),
        ("POST", "/workspaces/{workspace_id}/retrieve"),
    }),
    (workspaces.check_daily_budget, {
        ("POST", "/workspaces/{workspace_id}/faqs"),
        ("POST", "/workspaces/{workspace_id}/faqs/import"),
        ("PUT", "/workspaces/{workspace_id}/faqs/{faq_id}"),
        ("POST", "/workspaces/{workspace_id}/knowledge"),
        ("PUT", "/workspaces/{workspace_id}/knowledge/{knowledge_id}"),
    }),
])
def test_every_paid_route_has_its_guard(guard, routes):
    paths = app.openapi()["paths"]
    guarded = {
        (method, route.path.removeprefix("/api/v1"))
        for route in workspaces.router.routes
        if any(dep.call is guard for dep in route.dependant.dependencies)
        for method in route.methods
        if method.lower() in paths.get(route.path, {})
    }
    assert routes <= guarded


def test_a_new_writing_route_must_be_guarded_or_listed_as_free():
    free = {
        "/workspaces", "/workspaces/{workspace_id}/config", "/workspaces/{workspace_id}/conversations",
        "/workspaces/{workspace_id}/conversations/{conversation_id}/messages",
        "/workspaces/{workspace_id}/conversations/{conversation_id}/pin",
        "/workspaces/{workspace_id}/conversations/{conversation_id}/unpin",
        "/workspaces/{workspace_id}/conversations/{conversation_id}/title",
        "/workspaces/{workspace_id}/recommend-keywords", "/workspaces/{workspace_id}/recommend-keywords/{position}",
        "/workspaces/{workspace_id}/faqs/preview-import",
    }
    guards = {workspaces.check_chat_limits, workspaces.check_daily_budget}
    unguarded = {
        route.path.removeprefix("/api/v1") for route in workspaces.router.routes
        if route.methods & {"POST", "PUT", "PATCH"} and not guards & {dep.call for dep in route.dependant.dependencies}
    }
    assert unguarded == free


def test_stopping_an_answer_does_not_use_up_the_day():
    long_prompt = [{"role": "system", "content": "x" * 15000}]
    cost = estimate_chat_usage(long_prompt, 0, CHAT_MAX_TOKENS)["cost"]
    assert 0.0006 < cost < 0.005  # above the dearest answer recorded so far, below a tenth of the daily budget


@pytest.mark.parametrize(("spent", "status"), [(Decimal("0.04999999"), None), (Decimal("0.05"), 429), (None, 503)])
def test_budget_checks_utc_range_and_fails_closed(monkeypatch, spent, status):
    def read(query, params):
        start, end = params
        assert start.tzinfo == UTC and start.hour == start.minute == start.second == start.microsecond == 0
        assert end - start == timedelta(days=1)
        assert "created_at >= %s AND created_at < %s" in query
        if spent is None:
            raise RuntimeError("database unavailable")
        return {"spent": spent}

    monkeypatch.setattr(settings, "DAILY_BUDGET_USD", 0.05)
    monkeypatch.setattr(workspaces, "fetch_one", read)
    if status is None:
        workspaces.check_daily_budget()
    else:
        with pytest.raises(HTTPException) as error:
            workspaces.check_daily_budget()
        assert error.value.status_code == status
        if status == 429:
            assert error.value.detail["code"] == "daily_budget"


def test_speed_precedes_budget_and_expires_without_extending_on_refusal(monkeypatch):
    checked = []
    times = iter([0, 1, 59, 60])
    monkeypatch.setattr(settings, "CHAT_PER_MINUTE", 2)
    monkeypatch.setattr(workspaces, "_chat_starts", deque())
    monkeypatch.setattr(workspaces, "time", type("Clock", (), {"monotonic": times.__next__}))
    monkeypatch.setattr(workspaces, "check_daily_budget", lambda: checked.append("budget"))

    workspaces.check_chat_limits()
    workspaces.check_chat_limits()
    with pytest.raises(HTTPException) as error:
        workspaces.check_chat_limits()
    assert error.value.status_code == 429 and error.value.detail["code"] == "too_fast"
    assert checked == ["budget", "budget"]
    workspaces.check_chat_limits()
    assert checked == ["budget", "budget", "budget"]


@pytest.mark.parametrize(("model", "body", "field", "limit"), [
    (ChatRequest, {"workspace_id": "w"}, "message", 1000),
    (RetrieveRequest, {}, "query", 1000),
    (ConversationMessageInput, {"role": "assistant"}, "content", 4000),
    (WorkspaceConfigUpdate, {}, "system_prompt", 4000),
    (FAQInput, {"answer": "a"}, "question", 1000),
    (FAQInput, {"question": "q"}, "answer", 4000),
    (KnowledgeTextInput, {"type": "text", "content": "c"}, "title", 500),
    (KnowledgeTextUpdate, {}, "title", 500),
    (KnowledgeTextUpdate, {}, "content", 200000),
])
def test_input_bounds(model, body, field, limit):
    model.model_validate(body | {field: "x" * limit})
    with pytest.raises(ValidationError):
        model.model_validate(body | {field: "x" * (limit + 1)})


def test_faq_create_and_import_share_row_and_field_limits():
    faq = {"question": "q", "answer": "a"}
    assert len(FAQBatchInput(faqs=[faq] * 200).faqs) == 200
    with pytest.raises(ValidationError):
        FAQBatchInput(faqs=[faq] * 201)

    def table(rows):
        return ("question,answer\n" + rows).encode()

    assert len(parse_faq_table("faqs.csv", table("q,a\n" * 200))) == 200
    for rows in ("q,a\n" * 201, "q" * 1001 + ",a\n", "q," + "a" * 4001 + "\n"):
        with pytest.raises(HTTPException) as error:
            parse_faq_table("faqs.csv", table(rows))
        assert error.value.status_code == 422


def test_multipart_document_title_limit():
    assert workspaces.document_title({"title": "x" * 500}) == "x" * 500
    with pytest.raises(HTTPException) as error:
        workspaces.document_title({"title": "x" * 501})
    assert error.value.status_code == 422


def test_budget_and_speed_rejections_happen_before_stream_and_daily_count(monkeypatch):
    monkeypatch.setattr(settings, "API_KEY", "")
    monkeypatch.setattr(settings, "DAILY_BUDGET_USD", 0.05)
    monkeypatch.setattr(settings, "CHAT_PER_MINUTE", 1)
    monkeypatch.setattr(workspaces, "_chat_starts", deque())
    monkeypatch.setattr(workspaces, "time", type("Clock", (), {"monotonic": lambda: 10}))
    monkeypatch.setattr(workspaces, "take_chat_quota", lambda: pytest.fail("Refused request used a daily question"))
    monkeypatch.setattr(workspaces, "ensure_workspace", lambda *_: pytest.fail("Refused request reached handler"))
    monkeypatch.setattr(workspaces, "fetch_one", lambda *_: {"spent": Decimal("0.05")})

    client = TestClient(app)
    path = "/api/v1/chat/stream"
    question = {"workspace_id": "w", "message": "Cúm là gì?"}
    budget = client.post(path, json=question)
    assert budget.status_code == 429 and budget.json()["error"]["code"] == "daily_budget"

    def unexpected_read(*args):
        pytest.fail("Rate-limited request reached the budget query")

    monkeypatch.setattr(workspaces, "fetch_one", unexpected_read)
    speed = client.post(path, json=question)
    assert speed.status_code == 429 and speed.json()["error"]["code"] == "too_fast"
