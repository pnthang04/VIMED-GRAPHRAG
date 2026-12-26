"""Backend calls, answer formatting and the login check. No Chainlit import, so CI can test them."""
import asyncio
import hmac
import json
import logging
import re
import time
from collections import deque

import httpx

logger = logging.getLogger("vimed")

MAX_QUESTION_LENGTH = 1000  # the backend rejects longer messages
DISCLAIMER = "Thông tin chỉ mang tính tham khảo, không thay thế việc thăm khám hoặc tư vấn của bác sĩ. Nếu là tình huống cấp cứu, hãy gọi 115."
INCOMPLETE = "Câu trả lời bị ngắt giữa chừng nên chưa đầy đủ."


EMERGENCY = " Nếu là tình huống cấp cứu, hãy gọi 115 ngay."  # a refused question gets no answer and no disclaimer
LIMIT_MESSAGES = {
    "too_fast": "Bạn hỏi quá nhanh. Vui lòng chờ một phút." + EMERGENCY,
    "daily_limit": "Hôm nay đã hết lượt hỏi. Vui lòng quay lại ngày mai." + EMERGENCY,
    "daily_budget": "Hôm nay đã hết ngân sách. Vui lòng quay lại ngày mai." + EMERGENCY,
}


def limit_message(response: httpx.Response, fallback: str) -> str:
    try:
        code = response.json()["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return fallback
    return LIMIT_MESSAGES.get(code, fallback) if isinstance(code, str) else fallback


class LoginGuard:
    # The site has one shared account and no client address it can trust (X-Forwarded-For can be forged), so wrong
    # passwords are counted for the whole site: 5 within 5 minutes pause every login. Refused attempts are not
    # counted, so the pause ends by itself, and browsers already signed in keep their 15-day cookie. Attempts with
    # another username are ignored, so an owner with a private APP_USERNAME cannot be paused by strangers at all.
    # At most 1,440 guesses a day is hopeless against a long random password.
    LIMIT = 5
    SECONDS = 300

    def __init__(self, username, password, clock=time.monotonic):
        self.username, self.password, self.clock = username.encode(), password.encode(), clock
        self.wrong_at = deque(maxlen=self.LIMIT)

    def accepts(self, username, password) -> bool:
        now = self.clock()
        paused = len(self.wrong_at) == self.LIMIT and now - self.wrong_at[0] < self.SECONDS
        if paused or not hmac.compare_digest(username.encode(), self.username):
            return False
        if hmac.compare_digest(password.encode(), self.password):
            return True
        self.wrong_at.append(now)
        return False


async def is_ready(client, timeout) -> bool:
    try:
        response = await client.get("/health", timeout=timeout)
    except httpx.RequestError:
        return False
    # While a free server boots, the hosting platform may answer in its place with an HTML page
    return response.status_code == 200 and "json" in response.headers.get("content-type", "")


async def wait_until_ready(client, on_starting, limit=120, pause=3) -> bool:
    """Wait for a sleeping backend, which needs 60 to 90 seconds to boot. Only /health is retried: it is free."""
    if await is_ready(client, timeout=5):
        return True
    await on_starting()
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        await asyncio.sleep(pause)
        if await is_ready(client, timeout=30):
            return True
    return False


async def read_events(chunks):
    """Yield (event, data) for each event in the text chunks of an SSE response."""
    buffer = ""
    async for chunk in chunks:
        # Lines end at \n only. httpx's aiter_lines also splits at U+2028, which is legal inside the JSON
        buffer += chunk.replace("\r", "")
        while "\n\n" in buffer:
            block, buffer = buffer.split("\n\n", 1)
            fields = {}
            for line in block.split("\n"):
                name, _, value = line.partition(":")
                fields[name] = value.removeprefix(" ")
            if "data" in fields:
                yield fields.get("event"), json.loads(fields["data"])


async def ask(client, question, sources, on_token) -> bool:
    """Send one question, fill `sources`, pass tokens on, and tell whether the answer is complete.

    The question is sent once and never retried: the backend may have accepted it, and each question costs money.
    """
    try:
        async with client.stream("POST", "/api/v1/chat/stream", json=question) as response:
            if response.status_code == 429:
                await response.aread()
            response.raise_for_status()
            async for event, data in read_events(response.aiter_text()):
                if event == "sources":
                    sources.extend(data["sources"])
                elif event == "token":
                    await on_token(data["token"])
                elif event in ("done", "error"):
                    return event == "done"
    except (httpx.RequestError, ValueError) as error:
        logger.warning("Mất kết nối khi đang nhận câu trả lời (%s)", type(error).__name__)
    return False


def format_sources(sources, text) -> str:
    """List the sources that the answer cites. Item n of `sources` is the [n] of the answer."""
    cited = {int(number) for number in re.findall(r"\[(\d{1,3})\]", text)}
    lines = []
    for number, source in enumerate(sources, 1):
        if number not in cited:  # the backend sends every article the model was given
            continue
        # One line, with every ASCII punctuation mark escaped, so a title cannot open a link, a tag or a heading
        title = " ".join((source.get("title") or "").split()) or "Không có tiêu đề"
        title = re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", title)
        url = source.get("source_url") or ""
        if re.fullmatch(r"https?://[^\s<>\\]+", url):
            title = f"[{title}](<{url}>)"
        lines.append(rf"\[{number}\] {title}")  # Markdown would renumber "2." and "3." as 1 and 2
    return "**Nguồn tham khảo**\n\n" + "  \n".join(lines) if lines else ""


def finish_answer(text, complete, sources) -> str:
    parts = [text, "" if complete else f"**{INCOMPLETE}**", format_sources(sources, text), f"_{DISCLAIMER}_"]
    return "\n\n".join(part for part in parts if part)
