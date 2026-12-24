import hmac
import os
from uuid import uuid4
import httpx
import chainlit as cl

API_URL = os.getenv("CHATBOT_API_URL", "http://127.0.0.1:8508").rstrip("/")
API_KEY = os.getenv("API_KEY", "")
DEFAULT_WORKSPACE_ID = os.getenv("WORKSPACE_ID", "default")
DISCLAIMER = "Thông tin chỉ mang tính tham khảo, không thay thế việc thăm khám hoặc tư vấn của bác sĩ. Nếu là tình huống cấp cứu, hãy gọi 115."

APP_USERNAME = os.getenv("APP_USERNAME") or "admin"
APP_PASSWORD = os.getenv("APP_PASSWORD", "")

if APP_PASSWORD:  # Chainlit also needs CHAINLIT_AUTH_SECRET and refuses to start without it
    @cl.password_auth_callback
    def login(username: str, password: str):
        name_ok = hmac.compare_digest(username.encode(), APP_USERNAME.encode())
        password_ok = hmac.compare_digest(password.encode(), APP_PASSWORD.encode())
        return cl.User(identifier=APP_USERNAME) if name_ok and password_ok else None

async def api(method, path, **kwargs):
    headers = {"X-API-Key": API_KEY} if API_KEY else {}
    async with httpx.AsyncClient(timeout=120, headers=headers) as client:
        response = await client.request(method, API_URL + path, **kwargs)
        response.raise_for_status()
        return response.json() if response.content else None

def workspace_path(resource=""):
    wid = cl.user_session.get("workspace_id") or DEFAULT_WORKSPACE_ID
    return f"/api/v1/workspaces/{wid}/{resource}".rstrip("/")

@cl.on_chat_start
async def start():
    cl.user_session.set("workspace_id", DEFAULT_WORKSPACE_ID)
    cl.user_session.set("conversation_id", str(uuid4()))
    await cl.Message(content=f"Xin chào, tôi có thể giúp bạn tìm hiểu thông tin sức khỏe.\n\n_{DISCLAIMER}_").send()

@cl.on_message
async def message(msg: cl.Message):
    wid = cl.user_session.get("workspace_id") or DEFAULT_WORKSPACE_ID
    try:
        result = await api("POST", "/api/v1/chat", json={"workspace_id": wid, "message": msg.content,
                                "conversation_id": cl.user_session.get("conversation_id")})
        await cl.Message(content=result.get("answer", "Hiện chưa có câu trả lời.") + "\n\n_" + DISCLAIMER + "_").send()
    except httpx.HTTPStatusError as error:
        text = ("Hôm nay đã hết lượt hỏi, vui lòng quay lại vào ngày mai." if error.response.status_code == 429
                else "Không thể hoàn tất câu trả lời. Vui lòng thử lại sau.")
        await cl.Message(content=text).send()
    except Exception:
        await cl.Message(content="Không thể kết nối dịch vụ. Vui lòng thử lại sau.").send()

@cl.on_chat_resume
async def resume(thread):
    cl.user_session.set("workspace_id", thread.get("metadata", {}).get("workspace_id", DEFAULT_WORKSPACE_ID))
