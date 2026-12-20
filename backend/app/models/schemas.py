from typing import List, Literal, Optional

from pydantic import BaseModel, Field
from uuid import UUID


MESSAGE_MAX_LENGTH = 4000


class ChatRequest(BaseModel):
    workspace_id: str = Field(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    message: str = Field(..., min_length=1, max_length=MESSAGE_MAX_LENGTH)
    conversation_id: Optional[UUID] = None
    route: Optional[Literal["auto", "chat", "faq", "knowledge", "web_search", "hybrid"]] = "auto"


class ChatResponse(BaseModel):
    answer: str
    route: Optional[Literal["chat", "faq", "knowledge", "web_search", "hybrid", "react"]] = None
    conversation_id: Optional[UUID] = None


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
    system_prompt: str


class RecommendKeywordInput(BaseModel):
    key: str = Field(..., min_length=1, max_length=100)
    value: str = Field(..., min_length=1, max_length=MESSAGE_MAX_LENGTH)


class RecommendKeywordUpdate(BaseModel):
    items: List[RecommendKeywordInput] = Field(default_factory=list, max_length=5)


class FAQInput(BaseModel):
    id: Optional[str] = None
    question: str = Field(..., min_length=1)
    answer: str = Field(..., min_length=1)


class FAQBatchInput(BaseModel):
    faqs: List[FAQInput] = Field(..., min_length=1)


class KnowledgeTextInput(BaseModel):
    type: Literal["text"]
    title: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1, max_length=200000)


class KnowledgeTextUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1)
    content: Optional[str] = Field(None, min_length=1)
