from threading import Lock

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from app.config import DATABASE_URL

_initialized = False
_lock = Lock()


def connect():
    connection = psycopg.connect(DATABASE_URL, row_factory=dict_row)
    try:
        ensure_schema(connection)
        register_vector(connection)
        return connection
    except Exception:
        connection.close()
        raise


def ensure_schema(connection) -> None:
    global _initialized
    if _initialized:
        return
    with _lock:
        if _initialized:
            return
        with connection.cursor() as cursor:
            cursor.execute("""
                CREATE EXTENSION IF NOT EXISTS vector;
                CREATE TABLE IF NOT EXISTS workspaces (
                    workspace_id TEXT PRIMARY KEY,
                    system_prompt TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ
                );
                CREATE TABLE IF NOT EXISTS faqs (
                    id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL REFERENCES workspaces(workspace_id) ON DELETE CASCADE,
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    embedding vector(1536),
                    PRIMARY KEY (workspace_id, id)
                );
                CREATE TABLE IF NOT EXISTS knowledge (
                    id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL REFERENCES workspaces(workspace_id) ON DELETE CASCADE,
                    type TEXT NOT NULL CHECK (type IN ('text', 'document')),
                    title TEXT NOT NULL,
                    content TEXT,
                    status TEXT NOT NULL CHECK (status IN ('processing', 'ready', 'failed')),
                    file_path TEXT,
                    error TEXT,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ,
                    PRIMARY KEY (workspace_id, id)
                );
                CREATE TABLE IF NOT EXISTS knowledge_chunks (
                    workspace_id TEXT NOT NULL,
                    knowledge_id TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    embedding vector(1536),
                    PRIMARY KEY (workspace_id, knowledge_id, position),
                    FOREIGN KEY (workspace_id, knowledge_id)
                        REFERENCES knowledge(workspace_id, id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS conversations (
                    id UUID NOT NULL,
                    workspace_id TEXT NOT NULL REFERENCES workspaces(workspace_id) ON DELETE CASCADE,
                    title TEXT NOT NULL DEFAULT 'Cuộc trò chuyện mới',
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    PRIMARY KEY (workspace_id, id)
                );
                CREATE TABLE IF NOT EXISTS conversation_messages (
                    id UUID NOT NULL,
                    workspace_id TEXT NOT NULL,
                    conversation_id UUID NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    PRIMARY KEY (workspace_id, id),
                    FOREIGN KEY (workspace_id, conversation_id)
                        REFERENCES conversations(workspace_id, id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS recommend_keywords (
                    workspace_id TEXT NOT NULL REFERENCES workspaces(workspace_id) ON DELETE CASCADE,
                    position SMALLINT NOT NULL CHECK (position BETWEEN 0 AND 4),
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    PRIMARY KEY (workspace_id, position)
                );
                CREATE INDEX IF NOT EXISTS idx_faqs_workspace ON faqs(workspace_id);
                CREATE INDEX IF NOT EXISTS idx_chunks_workspace ON knowledge_chunks(workspace_id);
                CREATE INDEX IF NOT EXISTS idx_conversations_workspace_updated
                    ON conversations(workspace_id, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_conversation_messages_conversation
                    ON conversation_messages(workspace_id, conversation_id, created_at, id);
                ALTER TABLE conversations ADD COLUMN IF NOT EXISTS is_pinned BOOLEAN NOT NULL DEFAULT FALSE;
                ALTER TABLE faqs ADD COLUMN IF NOT EXISTS embedding vector(1536);
                ALTER TABLE knowledge_chunks ADD COLUMN IF NOT EXISTS embedding vector(1536);
                CREATE INDEX IF NOT EXISTS idx_faqs_search ON faqs
                    USING GIN (to_tsvector('simple', question || ' ' || answer));
                CREATE INDEX IF NOT EXISTS idx_chunks_search ON knowledge_chunks
                    USING GIN (to_tsvector('simple', content));
                CREATE INDEX IF NOT EXISTS idx_faqs_embedding ON faqs
                    USING hnsw (embedding vector_cosine_ops);
                CREATE INDEX IF NOT EXISTS idx_chunks_embedding ON knowledge_chunks
                    USING hnsw (embedding vector_cosine_ops);
                CREATE TABLE IF NOT EXISTS chat_daily (
                    day DATE PRIMARY KEY,
                    questions INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS ai_usage (
                    id BIGSERIAL PRIMARY KEY,
                    workspace_id TEXT,
                    operation TEXT NOT NULL,
                    provider TEXT NOT NULL DEFAULT 'openrouter',
                    model TEXT NOT NULL,
                    request_id TEXT,
                    trace_id UUID,
                    prompt_tokens INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    cached_tokens INTEGER NOT NULL DEFAULT 0,
                    search_units INTEGER NOT NULL DEFAULT 0,
                    cost_usd NUMERIC(12, 8) NOT NULL DEFAULT 0,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                ALTER TABLE ai_usage ADD COLUMN IF NOT EXISTS cost_usd NUMERIC(12, 8) NOT NULL DEFAULT 0;
                ALTER TABLE ai_usage ADD COLUMN IF NOT EXISTS trace_id UUID;
                ALTER TABLE ai_usage ADD COLUMN IF NOT EXISTS duration_ms INTEGER NOT NULL DEFAULT 0;
                ALTER TABLE ai_usage ADD COLUMN IF NOT EXISTS cached_tokens INTEGER NOT NULL DEFAULT 0;
                CREATE INDEX IF NOT EXISTS idx_ai_usage_trace ON ai_usage(trace_id);
                CREATE OR REPLACE VIEW ai_usage_by_trace AS
                SELECT
                    trace_id,
                    MIN(workspace_id) AS workspace_id,
                    MIN(created_at) AS started_at,
                    COUNT(*) FILTER (WHERE operation <> 'chat_request_total') AS model_calls,
                    STRING_AGG(DISTINCT model, ', ') FILTER (WHERE operation <> 'chat_request_total') AS models_used,
                    SUM(prompt_tokens) AS prompt_tokens,
                    SUM(total_tokens) AS total_tokens,
                    SUM(search_units) AS search_units,
                    SUM(cost_usd) AS cost_usd,
                    MAX(duration_ms) FILTER (WHERE operation = 'chat_request_total') AS total_duration_ms
                FROM ai_usage
                WHERE trace_id IS NOT NULL
                GROUP BY trace_id;
            """)
        connection.commit()
        _initialized = True


def fetch_one(query: str, params=()):
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(query, params)
        return cursor.fetchone()


def fetch_all(query: str, params=()):
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(query, params)
        return cursor.fetchall()


def execute(query: str, params=()):
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(query, params)
        return cursor.rowcount
