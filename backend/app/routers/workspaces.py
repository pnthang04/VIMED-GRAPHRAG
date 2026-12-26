import asyncio
import json
import logging
import shutil
import time
from collections import deque
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from threading import Lock
from uuid import uuid4

import anyio
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.config import settings
from app.database.postgres import connect, execute, fetch_all, fetch_one
from app.models.schemas import (
    TITLE_MAX_LENGTH, ChatRequest, ChatResponse, ConversationCreate, ConversationMessageBatchInput,
    ConversationTitleUpdate, FAQBatchInput, FAQInput, KnowledgeTextInput, KnowledgeTextUpdate,
    RecommendKeywordInput, RecommendKeywordUpdate, RetrieveRequest, WorkspaceConfigUpdate, WorkspaceCreate,
)
from app.services.chat_agent import ChatAgentService
from app.services.langsmith import span
from app.services.query_rewrite import search_query
from app.services.query_router import choose_chat_route
from app.services.rag_service import embed_faq, embed_texts, retrieve, trace_request_duration, vector_literal
from app.services.upstream import UpstreamError
from app.services.workspace_service import (
    DEFAULT_SYSTEM_PROMPT, UPLOAD_ROOT, create_text_knowledge, ensure_workspace, parse_faq_table,
    process_document, public, reindex_knowledge, save_upload, validate_upload,
)

logger = logging.getLogger("app")
router = APIRouter(prefix="/api/v1", tags=["workspaces"])
chat_service = ChatAgentService()

# The backend runs one server process and the site has one shared account.
_chat_starts: deque[float] = deque()
_chat_starts_lock = Lock()


def check_daily_budget():
    limit = settings.DAILY_BUDGET_USD
    if limit == 0:
        return
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        spent = fetch_one(
            "SELECT COALESCE(SUM(cost_usd), 0) AS spent FROM ai_usage "
            "WHERE created_at >= %s AND created_at < %s",
            (start, start + timedelta(days=1)),
        )["spent"]
    except Exception as exc:
        logger.error("Không thể đọc chi phí mô hình trong ngày (%s)", type(exc).__name__)
        raise HTTPException(503, detail="Không thể kiểm tra ngân sách") from None
    if spent >= Decimal(str(limit)):
        raise HTTPException(429, detail={"code": "daily_budget", "message": "Hôm nay đã hết ngân sách"})


def check_chat_limits():
    limit = settings.CHAT_PER_MINUTE
    if limit:
        with _chat_starts_lock:
            now = time.monotonic()
            while _chat_starts and _chat_starts[0] <= now - 60:
                _chat_starts.popleft()
            if len(_chat_starts) >= limit:
                raise HTTPException(429, detail={"code": "too_fast", "message": "Vui lòng chờ một phút"})
            _chat_starts.append(now)
    check_daily_budget()


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def not_found(resource: str):
    raise HTTPException(404, detail={"code": "not_found", "message": f"Không tìm thấy {resource}"})


def get_conversation_row(workspace_id: str, conversation_id: str):
    conversation = fetch_one(
        "SELECT * FROM conversations WHERE workspace_id = %s AND id = %s",
        (workspace_id, conversation_id),
    )
    if not conversation:
        not_found("conversation")
    return conversation


def take_chat_quota() -> date | None:
    """Count one question for today (UTC); refuse it when the daily limit is used up."""
    limit = settings.DAILY_CHAT_LIMIT
    if limit <= 0:
        return
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO chat_daily (day, questions) VALUES ((NOW() AT TIME ZONE 'UTC')::date, 1)
            ON CONFLICT (day) DO UPDATE SET questions = chat_daily.questions + 1
            WHERE chat_daily.questions < %s
            RETURNING day
            """,
            (limit,),
        )
        row = cursor.fetchone()
        if row is None:
            raise HTTPException(429, detail={"code": "daily_limit", "message": "Hôm nay đã hết lượt hỏi"})
        return row["day"]


def return_chat_quota(day: date | None, trace_id: str):
    """Refund the original day only if the failed question has no recorded cost."""
    if day is not None:
        execute(
            "UPDATE chat_daily SET questions = questions - 1 WHERE day = %s AND questions > 0 "
            "AND NOT EXISTS (SELECT 1 FROM ai_usage WHERE trace_id = %s AND cost_usd > 0)",
            (day, trace_id),
        )


def chat_span(request: ChatRequest, trace_id: str, conversation_id: str | None):
    # session_id groups the questions of one conversation in LangSmith
    return span("chat", inputs={"question": request.message},
                metadata={"workspace_id": request.workspace_id, "trace_id": trace_id, "session_id": conversation_id or trace_id})


def answer_events(request: ChatRequest, system_prompt: str, route: str, trace_id: str,
                  conversation_id: str | None, quota_day: date | None):
    """Run one counted question: one sources event, then the answer's tokens."""
    answered = False
    try:
        with closing(chat_service.stream_workspace_message(
            request.workspace_id,
            system_prompt,
            message=request.message,
            trace_id=trace_id,
            conversation_id=conversation_id,
            route=route,
        )) as events:
            for event in events:
                answered = answered or event["event"] == "token"
                yield event
    except Exception:
        if not answered:
            try:
                return_chat_quota(quota_day, trace_id)
            except Exception as exc:
                logger.error("Không thể hoàn lượt hỏi (%s)", type(exc).__name__)
        raise


def save_chat_turn(workspace_id: str, conversation_id: str, user_message: str, assistant_message: str):
    if not conversation_id:
        return
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO conversations (id, workspace_id, title)
            VALUES (%s, %s, %s)
            ON CONFLICT (workspace_id, id) DO UPDATE SET updated_at = NOW()
            """,
            (conversation_id, workspace_id, user_message.strip()[:200] or "Cuộc trò chuyện mới"),
        )
        cursor.execute(
            """
            INSERT INTO conversation_messages (id, workspace_id, conversation_id, role, content, created_at)
            VALUES (%s, %s, %s, 'user', %s, NOW()),
                   (%s, %s, %s, 'assistant', %s, NOW() + INTERVAL '1 millisecond')
            """,
            (
                str(uuid4()), workspace_id, conversation_id, user_message,
                str(uuid4()), workspace_id, conversation_id, assistant_message,
            ),
        )


@router.post("/chat", response_model=ChatResponse, dependencies=[Depends(check_chat_limits)])
def chat(request: ChatRequest):
    started = time.perf_counter()
    trace_id = str(uuid4())
    workspace = ensure_workspace(request.workspace_id)
    quota_day = take_chat_quota()
    route = choose_chat_route(request.message, request.route)
    conversation_id = str(request.conversation_id) if request.conversation_id else None
    with chat_span(request, trace_id, conversation_id) as rt:
        events = list(answer_events(request, workspace["system_prompt"], route, trace_id, conversation_id, quota_day))
        sources = events[0]["sources"]
        answer = "".join(event["token"] for event in events[1:])
        if rt:
            rt.end(outputs={"answer": answer})
    if conversation_id:
        save_chat_turn(request.workspace_id, conversation_id, request.message, answer)
    trace_request_duration(request.workspace_id, "chat_request_total", trace_id, round((time.perf_counter() - started) * 1000))
    return {"answer": answer, "sources": sources, "route": route, "conversation_id": conversation_id}


class ChatStreamingResponse(StreamingResponse):
    async def stream_response(self, send):
        try:
            await super().stream_response(send)
        finally:
            # A disconnect can happen in send(), while the body iterator is paused at yield.
            with anyio.CancelScope(shield=True):
                await self.body_iterator.aclose()


@router.post("/chat/stream", dependencies=[Depends(check_chat_limits)])
async def chat_stream(request: ChatRequest):
    workspace = await asyncio.to_thread(ensure_workspace, request.workspace_id)
    quota_day = await asyncio.to_thread(take_chat_quota)
    started = time.perf_counter()
    trace_id = str(uuid4())
    conversation_id = str(request.conversation_id) if request.conversation_id else None

    async def events():
        try:
            with chat_span(request, trace_id, conversation_id) as rt:
                yield sse("purpose", {"purpose": "Đang tìm thông tin tham khảo"})
                route = choose_chat_route(request.message, request.route)
                yield sse("route", {"route": route})
                answer_parts = []
                iterator = answer_events(request, workspace["system_prompt"], route, trace_id, conversation_id, quota_day)
                try:
                    while (agent_event := await anyio.to_thread.run_sync(next, iterator, None)) is not None:
                        event = agent_event.pop("event")
                        if event == "token":
                            answer_parts.append(agent_event["token"])
                        yield sse(event, agent_event)
                finally:
                    # run_sync waits for any pending next() before we close the generator.
                    with anyio.CancelScope(shield=True):
                        await anyio.to_thread.run_sync(iterator.close)
                full_answer = "".join(answer_parts).strip()
                if rt:
                    rt.end(outputs={"answer": full_answer})
                if conversation_id and full_answer:
                    await asyncio.to_thread(save_chat_turn, request.workspace_id, conversation_id, request.message, full_answer)
                await asyncio.to_thread(
                    trace_request_duration, request.workspace_id, "chat_request_total", trace_id,
                    round((time.perf_counter() - started) * 1000),
                )
                yield sse("done", {"route": route, "conversation_id": conversation_id})
        except UpstreamError as exc:
            yield sse("error", {"message": str(exc)})
        except Exception as exc:
            logger.error("Chat stream lỗi (%s)", type(exc).__name__)
            yield sse("error", {"message": "Không thể hoàn tất câu trả lời"})

    return ChatStreamingResponse(events(), media_type="text/event-stream")


@router.post("/workspaces/{workspace_id}/retrieve", dependencies=[Depends(check_chat_limits)])
def post_retrieve(workspace_id: str, body: RetrieveRequest):
    """Run the paid rewrite, embedding and rerank without generating an answer."""
    ensure_workspace(workspace_id)
    take_chat_quota()
    search, terms = search_query(workspace_id, body.query)
    passages, facts = retrieve(workspace_id, body.query, "knowledge", graph=body.graph, limit=body.limit,
                               search=search, terms=terms)
    return {
        "items": [{"knowledge_id": item["source_id"], "title": item["title"], "source_url": item["source_url"],
                   "content": item["content"], "score": item["rerank_score"]} for item in passages],
        "facts": [{"src": fact["src"], "relation": fact["relation"], "dst": fact["dst"], "evidence": fact["evidence"],
                   "knowledge_id": fact["source_id"], "title": fact["title"], "source_url": fact["source_url"]}
                  for fact in facts],
    }


@router.post("/workspaces/{workspace_id}/conversations", status_code=201)
def post_conversation(workspace_id: str, body: ConversationCreate):
    ensure_workspace(workspace_id)
    conversation_id = str(body.id or uuid4())
    return public(fetch_one(
        "INSERT INTO conversations (id, workspace_id, title) VALUES (%s, %s, %s) "
        "ON CONFLICT (workspace_id, id) DO UPDATE SET title = EXCLUDED.title, updated_at = NOW() RETURNING *",
        (conversation_id, workspace_id, body.title),
    ))


@router.get("/workspaces/{workspace_id}/conversations")
def get_conversations(workspace_id: str):
    ensure_workspace(workspace_id)
    return {"items": fetch_all(
        "SELECT * FROM conversations WHERE workspace_id = %s ORDER BY is_pinned DESC, updated_at DESC",
        (workspace_id,),
    )}


@router.get("/workspaces/{workspace_id}/conversations/{conversation_id}")
def get_conversation(workspace_id: str, conversation_id: str):
    return public(get_conversation_row(workspace_id, conversation_id))


@router.post("/workspaces/{workspace_id}/conversations/{conversation_id}/messages", status_code=201)
def post_conversation_messages(workspace_id: str, conversation_id: str, body: ConversationMessageBatchInput):
    ensure_workspace(workspace_id)
    get_conversation_row(workspace_id, conversation_id)
    items = []
    for message in body.messages:
        message_id = str(message.id or uuid4())
        items.append(public(fetch_one(
            "INSERT INTO conversation_messages (id, workspace_id, conversation_id, role, content) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING *",
            (message_id, workspace_id, conversation_id, message.role, message.content),
        )))
    execute(
        "UPDATE conversations SET updated_at = NOW() WHERE workspace_id = %s AND id = %s",
        (workspace_id, conversation_id),
    )
    return {"items": items}


@router.get("/workspaces/{workspace_id}/conversations/{conversation_id}/messages")
def get_conversation_messages(workspace_id: str, conversation_id: str):
    ensure_workspace(workspace_id)
    get_conversation_row(workspace_id, conversation_id)
    return {"items": fetch_all(
        "SELECT * FROM conversation_messages WHERE workspace_id = %s AND conversation_id = %s "
        "ORDER BY created_at, id",
        (workspace_id, conversation_id),
    )}


@router.delete("/workspaces/{workspace_id}/conversations/{conversation_id}", status_code=204)
def delete_conversation(workspace_id: str, conversation_id: str):
    if not execute(
        "DELETE FROM conversations WHERE workspace_id = %s AND id = %s",
        (workspace_id, conversation_id),
    ):
        not_found("conversation")


@router.put("/workspaces/{workspace_id}/conversations/{conversation_id}/pin")
def pin_conversation(workspace_id: str, conversation_id: str):
    ensure_workspace(workspace_id)
    get_conversation_row(workspace_id, conversation_id)
    execute("UPDATE conversations SET is_pinned = FALSE WHERE workspace_id = %s", (workspace_id,))
    execute("UPDATE conversations SET is_pinned = TRUE WHERE workspace_id = %s AND id = %s", (workspace_id, conversation_id))
    return public(get_conversation_row(workspace_id, conversation_id))


@router.put("/workspaces/{workspace_id}/conversations/{conversation_id}/unpin")
def unpin_conversation(workspace_id: str, conversation_id: str):
    ensure_workspace(workspace_id)
    get_conversation_row(workspace_id, conversation_id)
    execute("UPDATE conversations SET is_pinned = FALSE WHERE workspace_id = %s AND id = %s", (workspace_id, conversation_id))
    return public(get_conversation_row(workspace_id, conversation_id))


@router.put("/workspaces/{workspace_id}/conversations/{conversation_id}/title")
def update_conversation_title(workspace_id: str, conversation_id: str, body: ConversationTitleUpdate):
    ensure_workspace(workspace_id)
    get_conversation_row(workspace_id, conversation_id)
    
    if body.title:
        title = body.title
    else:
        messages = fetch_all(
            "SELECT role, content FROM conversation_messages WHERE workspace_id = %s AND conversation_id = %s ORDER BY created_at",
            (workspace_id, conversation_id)
        )
        title = chat_service.generate_title(messages, workspace_id)
        
    execute(
        "UPDATE conversations SET title = %s, updated_at = NOW() WHERE workspace_id = %s AND id = %s",
        (title, workspace_id, conversation_id)
    )
    return public(get_conversation_row(workspace_id, conversation_id))


@router.get("/workspaces")
def list_workspaces():
    return {"items": fetch_all(
        """
        SELECT w.workspace_id, w.created_at, w.updated_at,
               (SELECT COUNT(*) FROM faqs f WHERE f.workspace_id = w.workspace_id) AS faq_count,
               (SELECT COUNT(*) FROM knowledge k WHERE k.workspace_id = w.workspace_id) AS knowledge_count,
               (SELECT COUNT(*) FROM conversations c WHERE c.workspace_id = w.workspace_id) AS conversation_count
        FROM workspaces w
        ORDER BY w.workspace_id
        """
    )}


@router.post("/workspaces", status_code=201)
def create_workspace(body: WorkspaceCreate):
    workspace = fetch_one(
        "INSERT INTO workspaces (workspace_id, system_prompt) VALUES (%s, %s) ON CONFLICT (workspace_id) DO NOTHING RETURNING *",
        (body.workspace_id, DEFAULT_SYSTEM_PROMPT),
    )
    if not workspace:
        raise HTTPException(409, detail={"code": "workspace_exists", "message": f"workspace_id '{body.workspace_id}' đã tồn tại"})
    return public(workspace)


@router.delete("/workspaces/{workspace_id}", status_code=204)
def delete_workspace(workspace_id: str):
    # Xóa cứng: FK ON DELETE CASCADE dọn faqs, knowledge(+chunks), conversations(+messages), recommend_keywords.
    # ai_usage không có FK nên được giữ lại để không mất lịch sử chi phí.
    if not fetch_one("DELETE FROM workspaces WHERE workspace_id = %s RETURNING workspace_id", (workspace_id,)):
        not_found("workspace")
    directory = (UPLOAD_ROOT / workspace_id).resolve()
    if directory.parent == UPLOAD_ROOT.resolve() and directory.is_dir():
        shutil.rmtree(directory, ignore_errors=True)


@router.get("/workspaces/{workspace_id}/config")
def get_config(workspace_id: str):
    return public(ensure_workspace(workspace_id))


@router.put("/workspaces/{workspace_id}/config")
def put_config(workspace_id: str, body: WorkspaceConfigUpdate):
    ensure_workspace(workspace_id)
    execute("UPDATE workspaces SET system_prompt = %s, updated_at = NOW() WHERE workspace_id = %s", (body.system_prompt, workspace_id))
    return public(fetch_one("SELECT * FROM workspaces WHERE workspace_id = %s", (workspace_id,)))


@router.get("/workspaces/{workspace_id}/recommend-keywords")
def get_recommend_keywords(workspace_id: str):
    ensure_workspace(workspace_id)
    return {"items": fetch_all(
        "SELECT position, key, value FROM recommend_keywords WHERE workspace_id = %s ORDER BY position",
        (workspace_id,),
    )}


def validate_recommend_position(position: int) -> None:
    if position < 0 or position > 4:
        raise HTTPException(422, detail={"code": "validation_error", "message": "position phải nằm trong khoảng 0-4"})


@router.put("/workspaces/{workspace_id}/recommend-keywords")
def put_recommend_keywords(workspace_id: str, body: RecommendKeywordUpdate):
    ensure_workspace(workspace_id)
    items = [item.model_dump() for item in body.items]
    rows = fetch_all(
        "WITH deleted AS ("
        "DELETE FROM recommend_keywords WHERE workspace_id = %s"
        ") "
        "INSERT INTO recommend_keywords (workspace_id, position, key, value) "
        "SELECT %s, ordinality - 1, item->>'key', item->>'value' "
        "FROM jsonb_array_elements(%s::jsonb) WITH ORDINALITY AS entry(item, ordinality) "
        "RETURNING position, key, value",
        (workspace_id, workspace_id, json.dumps(items, ensure_ascii=False)),
    )
    return {"items": sorted(rows, key=lambda row: row["position"])}


@router.post("/workspaces/{workspace_id}/recommend-keywords", status_code=201)
def post_recommend_keyword(workspace_id: str, body: RecommendKeywordInput):
    ensure_workspace(workspace_id)
    state = fetch_one(
        "SELECT COUNT(*) AS count, COALESCE(MAX(position), -1) AS max_position "
        "FROM recommend_keywords WHERE workspace_id = %s",
        (workspace_id,),
    )
    if state["count"] >= 5:
        raise HTTPException(400, detail={"code": "limit_exceeded", "message": "Chỉ được cấu hình tối đa 5 câu hỏi gợi ý"})
    return fetch_one(
        "INSERT INTO recommend_keywords (workspace_id, position, key, value) VALUES (%s, %s, %s, %s) "
        "RETURNING position, key, value",
        (workspace_id, state["max_position"] + 1, body.key, body.value),
    )


@router.put("/workspaces/{workspace_id}/recommend-keywords/{position}")
def put_recommend_keyword(workspace_id: str, position: int, body: RecommendKeywordInput):
    validate_recommend_position(position)
    ensure_workspace(workspace_id)
    item = fetch_one(
        "UPDATE recommend_keywords SET key = %s, value = %s WHERE workspace_id = %s AND position = %s "
        "RETURNING position, key, value",
        (body.key, body.value, workspace_id, position),
    )
    if not item:
        not_found("câu hỏi gợi ý")
    return item


@router.delete("/workspaces/{workspace_id}/recommend-keywords/{position}", status_code=204)
def delete_recommend_keyword(workspace_id: str, position: int):
    validate_recommend_position(position)
    ensure_workspace(workspace_id)
    item = fetch_one(
        "DELETE FROM recommend_keywords WHERE workspace_id = %s AND position = %s RETURNING position",
        (workspace_id, position),
    )
    if not item:
        not_found("câu hỏi gợi ý")
    execute(
        "UPDATE recommend_keywords SET position = position - 1 WHERE workspace_id = %s AND position > %s",
        (workspace_id, position),
    )


@router.post("/workspaces/{workspace_id}/faqs", status_code=201, dependencies=[Depends(check_daily_budget)])
def post_faqs(workspace_id: str, body: FAQBatchInput):
    ensure_workspace(workspace_id)
    if not body.faqs:
        return {"items": []}

    texts = [f"Câu hỏi: {faq.question}\nTrả lời: {faq.answer}" for faq in body.faqs]
    try:
        vectors = embed_texts(workspace_id, texts, "search_document")
    except Exception:
        raise HTTPException(500, detail={"code": "embedding_error", "message": "Không thể tạo embedding"})

    items = []
    with connect() as connection, connection.cursor() as cursor:
        for faq, vec in zip(body.faqs, vectors):
            faq_id = faq.id or str(uuid4())
            cursor.execute(
                """
                INSERT INTO faqs (id, workspace_id, question, answer, embedding)
                VALUES (%s, %s, %s, %s, %s::halfvec)
                ON CONFLICT (workspace_id, id) DO UPDATE
                SET question = EXCLUDED.question, answer = EXCLUDED.answer, embedding = EXCLUDED.embedding
                """,
                (faq_id, workspace_id, faq.question, faq.answer, vector_literal(vec)),
            )
            items.append({
                "id": faq_id,
                "workspace_id": workspace_id,
                "question": faq.question,
                "answer": faq.answer,
            })
    return {"items": items}


@router.post("/workspaces/{workspace_id}/faqs/preview-import")
async def preview_import_faqs(workspace_id: str, file: UploadFile = File(...)):
    filename = Path((file.filename or "").replace("\\", "/")).name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".xlsx", ".csv"}:
        raise HTTPException(422, detail={"code": "validation_error", "message": "Chỉ hỗ trợ file Excel (.xlsx) hoặc .csv"})

    data = await file.read(settings.MAX_UPLOAD_BYTES + 1)
    if not data:
        raise HTTPException(422, detail={"code": "validation_error", "message": "File tải lên không có dữ liệu"})

    try:
        faq_pairs = parse_faq_table(filename, data)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, detail={"code": "parse_error", "message": "Không thể đọc tệp"})

    ensure_workspace(workspace_id)
    if not faq_pairs:
        raise HTTPException(422, detail={"code": "empty_data", "message": "Không tìm thấy cặp câu hỏi - câu trả lời hợp lệ trong file"})

    return {
        "filename": filename,
        "total": len(faq_pairs),
        "items": faq_pairs,
    }

@router.post("/workspaces/{workspace_id}/faqs/import", status_code=201, dependencies=[Depends(check_daily_budget)])
async def import_faqs(workspace_id: str, file: UploadFile = File(...)):
    filename = Path((file.filename or "").replace("\\", "/")).name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".xlsx", ".csv"}:
        raise HTTPException(422, detail={"code": "validation_error", "message": "Chỉ hỗ trợ file Excel (.xlsx) hoặc .csv"})

    data = await file.read(settings.MAX_UPLOAD_BYTES + 1)
    if not data:
        raise HTTPException(422, detail={"code": "validation_error", "message": "File tải lên không có dữ liệu"})

    try:
        faq_pairs = parse_faq_table(filename, data)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, detail={"code": "parse_error", "message": "Không thể đọc tệp"})

    ensure_workspace(workspace_id)
    if not faq_pairs:
        raise HTTPException(422, detail={"code": "empty_data", "message": "Không tìm thấy cặp câu hỏi - câu trả lời hợp lệ trong file"})

    texts = [f"Câu hỏi: {p['question']}\nTrả lời: {p['answer']}" for p in faq_pairs]
    try:
        vectors = await asyncio.to_thread(embed_texts, workspace_id, texts, "search_document")
    except Exception:
        raise HTTPException(500, detail={"code": "embedding_error", "message": "Không thể tạo embedding"})

    items = []
    with connect() as connection, connection.cursor() as cursor:
        for pair, vec in zip(faq_pairs, vectors):
            faq_id = str(uuid4())
            cursor.execute(
                """
                INSERT INTO faqs (id, workspace_id, question, answer, embedding)
                VALUES (%s, %s, %s, %s, %s::halfvec)
                ON CONFLICT (workspace_id, id) DO UPDATE
                SET question = EXCLUDED.question, answer = EXCLUDED.answer, embedding = EXCLUDED.embedding
                """,
                (faq_id, workspace_id, pair["question"], pair["answer"], vector_literal(vec)),
            )
            items.append({
                "id": faq_id,
                "workspace_id": workspace_id,
                "question": pair["question"],
                "answer": pair["answer"],
            })

    return {
        "imported_count": len(items),
        "items": items,
    }

@router.get("/workspaces/{workspace_id}/faqs")
def get_faqs(workspace_id: str):
    ensure_workspace(workspace_id)
    return {"items": fetch_all("SELECT id, workspace_id, question, answer FROM faqs WHERE workspace_id = %s ORDER BY id", (workspace_id,))}


@router.put("/workspaces/{workspace_id}/faqs/{faq_id}", dependencies=[Depends(check_daily_budget)])
def put_faq(workspace_id: str, faq_id: str, body: FAQInput):
    embedding = embed_faq(workspace_id, body.question, body.answer)
    if not execute("UPDATE faqs SET question = %s, answer = %s, embedding = %s::halfvec WHERE workspace_id = %s AND id = %s", (body.question, body.answer, embedding, workspace_id, faq_id)):
        not_found("FAQ")
    return public(fetch_one("SELECT id, workspace_id, question, answer FROM faqs WHERE workspace_id = %s AND id = %s", (workspace_id, faq_id)))


@router.delete("/workspaces/{workspace_id}/faqs/{faq_id}", status_code=204)
def delete_faq(workspace_id: str, faq_id: str):
    if not execute("DELETE FROM faqs WHERE workspace_id = %s AND id = %s", (workspace_id, faq_id)):
        not_found("FAQ")


def document_title(form) -> str | None:
    title = form.get("title")
    if title is not None and (not isinstance(title, str) or not 1 <= len(title) <= TITLE_MAX_LENGTH):
        raise HTTPException(422, detail={"code": "validation_error", "message": f"Tiêu đề dài từ 1 đến {TITLE_MAX_LENGTH} ký tự"})
    return title


@router.post("/workspaces/{workspace_id}/knowledge", status_code=201, dependencies=[Depends(check_daily_budget)])
async def post_knowledge(request: Request, workspace_id: str, background_tasks: BackgroundTasks):
    content_type = request.headers.get("content-type", "")
    if content_type.startswith("application/json"):
        try:
            body = KnowledgeTextInput.model_validate(await request.json())
        except Exception:
            raise HTTPException(422, detail={"code": "validation_error", "message": "Dữ liệu không hợp lệ"})
        return await asyncio.to_thread(create_text_knowledge, workspace_id, body.title, body.content, body.source_url)
    form = await request.form()
    upload = form.get("file")
    title = document_title(form)
    if form.get("type") != "document" or not title or not isinstance(upload, StarletteUploadFile):
        raise HTTPException(422, detail={"code": "validation_error", "message": "Cần type=document, title và file"})
    data = await upload.read(settings.MAX_UPLOAD_BYTES + 1)
    validate_upload(upload.filename or "", data)
    ensure_workspace(workspace_id)
    knowledge_id = str(uuid4())
    path = save_upload(workspace_id, knowledge_id, upload.filename or "", data)
    execute(
        "INSERT INTO knowledge (id, workspace_id, type, title, status, file_path) VALUES (%s, %s, 'document', %s, 'processing', %s)",
        (knowledge_id, workspace_id, title, str(path)),
    )
    background_tasks.add_task(process_document, workspace_id, knowledge_id, path)
    return public(fetch_one("SELECT * FROM knowledge WHERE workspace_id = %s AND id = %s", (workspace_id, knowledge_id)), "file_path", "content", "error")


@router.get("/workspaces/{workspace_id}/knowledge")
def get_knowledge(workspace_id: str):
    ensure_workspace(workspace_id)
    rows = fetch_all("SELECT * FROM knowledge WHERE workspace_id = %s ORDER BY created_at", (workspace_id,))
    return {"items": [public(x, "content", "file_path", "error") for x in rows]}


@router.put("/workspaces/{workspace_id}/knowledge/{knowledge_id}", dependencies=[Depends(check_daily_budget)])
async def put_knowledge(request: Request, workspace_id: str, knowledge_id: str, background_tasks: BackgroundTasks):
    item = fetch_one("SELECT * FROM knowledge WHERE workspace_id = %s AND id = %s", (workspace_id, knowledge_id))
    if not item:
        not_found("knowledge")
    if request.headers.get("content-type", "").startswith("application/json"):
        if item["type"] != "text":
            raise HTTPException(415, detail={"code": "unsupported_media_type", "message": "Document cần multipart/form-data"})
        try:
            body = KnowledgeTextUpdate.model_validate(await request.json())
        except Exception:
            raise HTTPException(422, detail={"code": "validation_error", "message": "Dữ liệu không hợp lệ"})
        if body.title is not None:
            execute("UPDATE knowledge SET title = %s, updated_at = NOW() WHERE workspace_id = %s AND id = %s", (body.title, workspace_id, knowledge_id))
        if body.content is not None:
            await asyncio.to_thread(reindex_knowledge, workspace_id, knowledge_id, body.content)
        return public(fetch_one("SELECT * FROM knowledge WHERE workspace_id = %s AND id = %s", (workspace_id, knowledge_id)), "content", "file_path")
    form = await request.form()
    upload = form.get("file")
    if item["type"] != "document":
        raise HTTPException(415, detail={"code": "unsupported_media_type", "message": "Knowledge này không phải document"})
    title = document_title(form)
    if not isinstance(upload, StarletteUploadFile):
        if not title:
            raise HTTPException(422, detail={"code": "validation_error", "message": "Cần title hoặc file hợp lệ (.docx, .pdf, .xlsx, .csv, .txt)"})
        execute("UPDATE knowledge SET title = %s, updated_at = NOW() WHERE workspace_id = %s AND id = %s", (title, workspace_id, knowledge_id))
        return public(fetch_one("SELECT * FROM knowledge WHERE workspace_id = %s AND id = %s", (workspace_id, knowledge_id)), "content", "file_path")
    path = save_upload(workspace_id, knowledge_id, upload.filename or "", await upload.read(settings.MAX_UPLOAD_BYTES + 1))
    try:
        with connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT file_path FROM knowledge WHERE workspace_id = %s AND id = %s FOR UPDATE",
                           (workspace_id, knowledge_id))
            current = cursor.fetchone()
            if not current:
                not_found("knowledge")
            old_path = current["file_path"]
            cursor.execute("DELETE FROM knowledge_chunks WHERE workspace_id = %s AND knowledge_id = %s",
                           (workspace_id, knowledge_id))
            cursor.execute(
                "UPDATE knowledge SET file_path = %s, title = COALESCE(%s, title), status = 'processing', "
                "content = NULL, error = NULL, updated_at = NOW() WHERE workspace_id = %s AND id = %s",
                (str(path), title, workspace_id, knowledge_id),
            )
    except Exception:
        path.unlink(missing_ok=True)
        raise
    if old_path:
        Path(old_path).unlink(missing_ok=True)
    background_tasks.add_task(process_document, workspace_id, knowledge_id, path)
    return public(fetch_one("SELECT * FROM knowledge WHERE workspace_id = %s AND id = %s", (workspace_id, knowledge_id)), "content", "file_path")


@router.delete("/workspaces/{workspace_id}/knowledge/{knowledge_id}", status_code=204)
def delete_knowledge(workspace_id: str, knowledge_id: str):
    item = fetch_one("DELETE FROM knowledge WHERE workspace_id = %s AND id = %s RETURNING *", (workspace_id, knowledge_id))
    if not item:
        not_found("knowledge")
    if item.get("file_path"):
        Path(item["file_path"]).unlink(missing_ok=True)
