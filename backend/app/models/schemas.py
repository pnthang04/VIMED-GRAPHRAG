from typing import List, Literal, Optional

from pydantic import BaseModel, Field
from uuid import UUID


QUESTION_MAX_LENGTH = 1000
MESSAGE_MAX_LENGTH = 4000
SYSTEM_PROMPT_MAX_LENGTH = 4000
FAQ_BATCH_MAX_LENGTH = 200
KNOWLEDGE_CONTENT_MAX_LENGTH = 200000
TITLE_MAX_LENGTH = 500


class ChatRequest(BaseModel):
    workspace_id: str = Field(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    message: str = Field(..., min_length=1, max_length=QUESTION_MAX_LENGTH)
    conversation_id: Optional[UUID] = None
    route: Optional[Literal["auto", "chat", "faq", "knowledge", "web_search", "hybrid"]] = "auto"


class Source(BaseModel):
    title: str
    source_url: Optional[str] = None


class ChatResponse(BaseModel):
    answer: str
    sources: List[Source] = []  # in citation order: item 0 is [1]
    route: Optional[Literal["chat", "faq", "knowledge", "web_search", "hybrid", "react"]] = None
    conversation_id: Optional[UUID] = None


class RetrieveRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=QUESTION_MAX_LENGTH)
    graph: Optional[bool] = None  # null means the GRAPH_ENABLED setting
    limit: int = Field(default=6, ge=1, le=20)


class ConversationCreate(BaseModel):
    id: UUID | None = None
    title: str = Field(default="Cuộc trò chuyện mới", min_length=1, max_length=200)


class ConversationTitleUpdate(BaseModel):
    title: Optional[str] = Field(None, max_length=200)


class ConversationMessageInput(BaseModel):
    id: UUID | None = None
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=MESSAGE_MAX_LENGTH)


class ConversationMessageBatchInput(BaseModel):
    messages: List[ConversationMessageInput] = Field(..., min_length=1, max_length=50)


class WorkspaceCreate(BaseModel):
    workspace_id: str = Field(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class WorkspaceConfigUpdate(BaseModel):
    system_prompt: str = Field(..., max_length=SYSTEM_PROMPT_MAX_LENGTH)


class RecommendKeywordInput(BaseModel):
    key: str = Field(..., min_length=1, max_length=100)
    value: str = Field(..., min_length=1, max_length=MESSAGE_MAX_LENGTH)


class RecommendKeywordUpdate(BaseModel):
    items: List[RecommendKeywordInput] = Field(default_factory=list, max_length=5)


class FAQInput(BaseModel):
    id: Optional[str] = None
    question: str = Field(..., min_length=1, max_length=QUESTION_MAX_LENGTH)
    answer: str = Field(..., min_length=1, max_length=MESSAGE_MAX_LENGTH)


class FAQBatchInput(BaseModel):
    faqs: List[FAQInput] = Field(..., min_length=1, max_length=FAQ_BATCH_MAX_LENGTH)


class KnowledgeTextInput(BaseModel):
    type: Literal["text"]
    title: str = Field(..., min_length=1, max_length=TITLE_MAX_LENGTH)
    content: str = Field(..., min_length=1, max_length=KNOWLEDGE_CONTENT_MAX_LENGTH)
    source_url: Optional[str] = Field(None, max_length=2000, pattern=r"^https?://[^\s<>\"]+$")


class KnowledgeTextUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=TITLE_MAX_LENGTH)
    content: Optional[str] = Field(None, min_length=1, max_length=KNOWLEDGE_CONTENT_MAX_LENGTH)
