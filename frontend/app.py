import asyncio
import os

import chainlit as cl
import httpx

from chat_client import MAX_QUESTION_LENGTH, LoginGuard, ask, finish_answer, is_ready, limit_message, wait_until_ready

API_URL = os.getenv("CHATBOT_API_URL", "http://127.0.0.1:8508")
API_KEY = os.getenv("API_KEY", "")
WORKSPACE_ID = os.getenv("WORKSPACE_ID", "default")
APP_USERNAME = os.getenv("APP_USERNAME") or "admin"
APP_PASSWORD = os.getenv("APP_PASSWORD", "")

SEARCHING = "_Đang tìm thông tin tham khảo…_"
STARTING = "_Dịch vụ đang khởi động sau thời gian nghỉ, thường mất khoảng một phút. Câu hỏi của bạn sẽ được trả lời ngay sau đó…_"
STOPPED = "Đã dừng theo yêu cầu của bạn."
FAILED = "Không thể hoàn tất câu trả lời. Vui lòng thử lại sau."
UNREACHABLE = "Không thể kết nối dịch vụ. Vui lòng thử lại sau vài phút."
TOO_LONG = f"Câu hỏi quá dài. Vui lòng rút gọn còn tối đa {MAX_QUESTION_LENGTH} ký tự."
REJECTED = {
    401: "Dịch vụ chưa được cấu hình đúng. Vui lòng báo cho người quản trị.",
    422: TOO_LONG,
    429: "Hôm nay đã hết lượt hỏi, vui lòng quay lại vào ngày mai. Nếu là tình huống cấp cứu, hãy gọi 115 ngay.",
}

client = httpx.AsyncClient(base_url=API_URL, headers={"X-API-Key": API_KEY}, timeout=httpx.Timeout(120, connect=10))

if APP_PASSWORD:  # Chainlit also needs CHAINLIT_AUTH_SECRET to sign the login cookie
    guard = LoginGuard(APP_USERNAME, APP_PASSWORD)

    @cl.password_auth_callback
    def login(username: str, password: str):
        return cl.User(identifier=APP_USERNAME) if guard.accepts(username, password) else None


@cl.set_starters
async def starters():
    return [
        cl.Starter(label="Hen suyễn", message="Hen suyễn có những triệu chứng nào và nên tránh những tác nhân nào?"),
        cl.Starter(label="Tăng huyết áp", message="Tăng huyết áp gây ra những biến chứng gì và phòng ngừa thế nào?"),
        cl.Starter(label="Đái tháo đường típ 2", message="Những dấu hiệu thường gặp của đái tháo đường típ 2 là gì?"),
        cl.Starter(label="Đột quỵ", message="Làm sao nhận biết sớm dấu hiệu đột quỵ và cần làm gì ngay?"),
    ]


@cl.on_chat_start
async def start():
    # Wake a sleeping backend while the user is still typing. The session keeps the task from being collected
    cl.user_session.set("wake", asyncio.create_task(is_ready(client, timeout=60)))


@cl.on_message
async def answer(msg: cl.Message):
    if len(msg.content) > MAX_QUESTION_LENGTH:
        await cl.Message(content=TOO_LONG).send()
        return
    reply = cl.Message(content=SEARCHING)
    await reply.send()
    sources, complete, problem = [], False, FAILED

    async def on_starting():
        reply.content = STARTING
        await reply.update()

    async def on_token(token):
        await reply.stream_token(token, is_sequence=not reply.streaming)  # the first token replaces the status

    try:
        if await wait_until_ready(client, on_starting):
            # The browser keeps the thread id when this server restarts, so the backend still finds the conversation
            question = {"workspace_id": WORKSPACE_ID, "message": msg.content, "conversation_id": msg.thread_id}
            complete = await ask(client, question, sources, on_token)
        else:
            problem = UNREACHABLE
    except httpx.HTTPStatusError as error:
        problem = REJECTED.get(error.response.status_code, FAILED)
        if error.response.status_code == 429:
            problem = limit_message(error.response, problem)
    except asyncio.CancelledError:  # the Stop button
        problem = STOPPED
        raise
    finally:
        reply.content = finish_answer(reply.content, complete, sources) if reply.streaming else problem
        await reply.update()


@cl.on_stop
async def stop():
    # Chainlit has just posted "Task manually stopped." in English; the reply already says it in Vietnamese
    await cl.chat_context.get()[-1].remove()
