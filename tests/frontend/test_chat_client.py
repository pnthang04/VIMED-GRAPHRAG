import asyncio
import json

import httpx
import pytest

from frontend.chat_client import (
    DISCLAIMER, INCOMPLETE, LoginGuard, ask, finish_answer, format_sources, limit_message, read_events, wait_until_ready,
)

HEALTHY = httpx.Response(200, json={"status": "ok"})
QUESTION = {"workspace_id": "default", "message": "Hen suyễn là gì?", "conversation_id": None}


def event(name, **data):
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def make_client(handler):
    return httpx.AsyncClient(base_url="http://backend", transport=httpx.MockTransport(handler))


def run_events(*chunks):
    async def collect():
        async def stream():
            for chunk in chunks:
                yield chunk
        return [item async for item in read_events(stream())]
    return asyncio.run(collect())


class Body(httpx.AsyncByteStream):
    """Response body that can break off in the middle."""

    def __init__(self, text, error=None):
        self.data, self.error = text.encode(), error

    async def __aiter__(self):
        for start in range(0, len(self.data), 7):  # cuts events and multi-byte Vietnamese letters
            yield self.data[start:start + 7]
        if self.error:
            raise self.error


def run_ask(response):
    """Ask one question; return (complete, answer, sources, number of requests sent)."""
    requests, tokens, sources = [], [], []

    def handler(request):
        requests.append(json.loads(request.content))
        if isinstance(response, Exception):
            raise response
        return response

    async def on_token(token):
        tokens.append(token)

    complete = asyncio.run(ask(make_client(handler), QUESTION, sources, on_token))
    assert requests == [QUESTION]
    return complete, "".join(tokens), sources


def run_wait(*answers, limit=5):
    """Wait against scripted /health answers, the last of which repeats; return (ready, notices, paths requested)."""
    paths, notices, remaining = [], [], list(answers)

    def handler(request):
        paths.append(request.url.path)
        answer = remaining.pop(0) if len(remaining) > 1 else remaining[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def on_starting():
        notices.append("starting")

    ready = asyncio.run(wait_until_ready(make_client(handler), on_starting, limit=limit, pause=0))
    return ready, notices, paths


def test_events_survive_any_chunk_boundary():
    text = ": ping\n\n" + event("token", token="Hen suyễn\u2028\n\n") + event("done", route="faq")
    expected = [("token", {"token": "Hen suyễn\u2028\n\n"}), ("done", {"route": "faq"})]
    assert run_events(text) == expected
    assert run_events(*text) == expected
    assert run_events(*text.replace("\n", "\r\n")) == expected


def test_event_cut_off_at_the_end_is_dropped():
    assert run_events(event("token", token="a"), 'event: token\ndata: {"tok') == [("token", {"token": "a"})]


def test_ask_collects_answer_and_sources():
    sources = [{"title": "Hen suyễn", "source_url": "https://medlineplus.gov/asthma.html"}]
    body = (event("purpose", purpose="Đang tìm") + event("route", route="knowledge") + event("sources", sources=sources)
            + event("token", token="Hen suyễn ") + event("token", token="là bệnh [1].") + event("done"))
    assert run_ask(httpx.Response(200, stream=Body(body))) == (True, "Hen suyễn là bệnh [1].", sources)


def test_ask_works_without_sources_event():
    body = event("token", token="Chào bạn") + event("done")
    assert run_ask(httpx.Response(200, stream=Body(body))) == (True, "Chào bạn", [])


@pytest.mark.parametrize("ending, error", [
    (event("error", message="lỗi nội bộ"), None),
    ("", None),
    ("", httpx.ReadError("reset")),
    ("", httpx.ReadTimeout("slow")),
    ("event: token\ndata: <html>\n\n", None),
])
def test_broken_stream_keeps_partial_answer_and_is_not_resent(ending, error):
    body = event("sources", sources=[{"title": "A", "source_url": None}]) + event("token", token="Một phần") + ending
    response = httpx.Response(200, stream=Body(body, error))
    assert run_ask(response) == (False, "Một phần", [{"title": "A", "source_url": None}])


def test_lost_connection_is_not_resent():
    assert run_ask(httpx.RemoteProtocolError("closed")) == (False, "", [])


@pytest.mark.parametrize("status", [401, 422, 429, 502, 503])
def test_rejected_question_reports_its_status_and_is_not_resent(status):
    with pytest.raises(httpx.HTTPStatusError) as error:
        run_ask(httpx.Response(status, json={"error": {"message": "x"}}))
    assert error.value.response.status_code == status


@pytest.mark.parametrize(("body", "expected"), [
    ('{"error":{"code":"too_fast"}}', "Bạn hỏi quá nhanh. Vui lòng chờ một phút. Nếu là tình huống cấp cứu, hãy gọi 115 ngay."),
    ('{"error":{"code":"daily_limit"}}', "Hôm nay đã hết lượt hỏi. Vui lòng quay lại ngày mai. Nếu là tình huống cấp cứu, hãy gọi 115 ngay."),
    ('{"error":{"code":"daily_budget"}}', "Hôm nay đã hết ngân sách. Vui lòng quay lại ngày mai. Nếu là tình huống cấp cứu, hãy gọi 115 ngay."),
    ('{"error":{"code":"unknown"}}', "fallback"),
    ("<html>429</html>", "fallback"),
])
def test_streamed_rate_error_body_is_available_for_display(body, expected):
    with pytest.raises(httpx.HTTPStatusError) as error:
        run_ask(httpx.Response(429, stream=Body(body)))
    assert limit_message(error.value.response, "fallback") == expected


def test_awake_backend_needs_no_notice():
    assert run_wait(HEALTHY) == (True, [], ["/health"])


def test_cold_start_is_survived_with_one_notice():
    booting = [
        httpx.ConnectError("refused"), httpx.ReadTimeout("held"), httpx.Response(502), httpx.Response(503),
        httpx.Response(200, html="<h1>Service waking up</h1>"),
    ]
    assert run_wait(*booting, HEALTHY) == (True, ["starting"], ["/health"] * 6)


def test_backend_that_never_wakes_is_given_up():
    ready, notices, _ = run_wait(httpx.Response(503), limit=0.05)
    assert (ready, notices) == (False, ["starting"])


def test_sources_are_numbered_and_only_web_links_are_clickable():
    text = format_sources([
        {"title": "Hen suyễn", "source_url": "https://medlineplus.gov/asthma.html"},
        {"title": "Nội bộ", "source_url": None},
        {"title": "Mã độc", "source_url": "javascript:alert(1)"},
        {"title": "Thoát link", "source_url": "https://a.vn/> [x](javascript:alert(1))"},
        {"title": " ", "source_url": "http://a.vn/b_(c)"},
    ], "[1][2][3][4][5]")
    assert text.split("\n\n") == ["**Nguồn tham khảo**", "  \n".join([
        r"\[1\] [Hen suyễn](<https://medlineplus.gov/asthma.html>)",
        r"\[2\] Nội bộ",
        r"\[3\] Mã độc",
        r"\[4\] Thoát link",
        r"\[5\] [Không có tiêu đề](<http://a.vn/b_(c)>)",
    ])]
    assert format_sources([], "[1]") == ""


def test_only_cited_sources_are_listed_with_their_own_numbers():
    sources = [{"title": title, "source_url": None} for title in "ABC"]
    # not a Markdown list, which would show [2] and [3] as 1 and 2
    assert format_sources(sources, "Ý một [2][3], số lạ [9].").split("\n\n")[1] == "\\[2\\] B  \n\\[3\\] C"
    assert format_sources(sources, "Nguồn hiện có không có thông tin này.") == ""


def test_source_title_cannot_break_the_markdown():
    text = format_sources([{"title": "x](http://evil.vn)\n\n# <b>*Hen*", "source_url": "https://a.vn"}], "[1]")
    assert text.splitlines()[2:] == [r"\[1\] [x\]\(http\:\/\/evil\.vn\) \# \<b\>\*Hen\*](<https://a.vn>)"]


def test_answer_ends_with_sources_then_disclaimer():
    sources = [{"title": "A", "source_url": None}]
    assert finish_answer("Trả lời [1]", True, sources).split("\n\n") == [
        "Trả lời [1]", "**Nguồn tham khảo**", r"\[1\] A", f"_{DISCLAIMER}_",
    ]
    assert finish_answer("Một phần", False, []).split("\n\n") == ["Một phần", f"**{INCOMPLETE}**", f"_{DISCLAIMER}_"]


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def test_login_pauses_after_wrong_passwords_and_always_recovers():
    clock = Clock()
    guard = LoginGuard("bác sĩ", "đúng", clock)
    assert guard.accepts("bác sĩ", "đúng")
    for _ in range(LoginGuard.LIMIT):
        assert not guard.accepts("bác sĩ", "sai")
    assert not guard.accepts("bác sĩ", "đúng")

    clock.now += LoginGuard.SECONDS - 1
    assert not guard.accepts("bác sĩ", "sai")  # refused during the pause, so it must not extend it
    assert not guard.accepts("bác sĩ", "đúng")
    clock.now += 1
    assert guard.accepts("bác sĩ", "đúng")


def test_guesses_with_another_username_do_not_pause_the_owner():
    guard = LoginGuard("owner", "right", Clock())
    for _ in range(LoginGuard.LIMIT * 2):
        assert not guard.accepts("admin", "wrong")
        assert not guard.accepts("admin", "right")
    assert guard.accepts("owner", "right")
