"""Integration against a disposable, real PostgreSQL/pgvector service."""
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.database import postgres
from app.main import app
from app.routers import workspaces
from app.services import workspace_service, rag_service


@pytest.mark.integration
def test_workspace_and_vector_search(monkeypatch):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    monkeypatch.setattr(postgres, "DATABASE_URL", url)
    monkeypatch.setattr(settings, "API_KEY", "")
    monkeypatch.setattr(postgres, "_initialized", False)
    vector = [1.0] + [0.0] * 1535
    def embed(workspace_id, texts, input_type, trace_id=None):
        return [vector for _ in texts]
    monkeypatch.setattr(workspaces, "embed_texts", embed)
    monkeypatch.setattr(workspace_service, "embed_texts", embed)
    monkeypatch.setattr(rag_service, "embed_texts", embed)
    monkeypatch.setattr(rag_service, "rerank", lambda workspace, query, candidates, trace=None: candidates)
    left, right = f"test_{uuid4().hex}", f"test_{uuid4().hex}"
    client = TestClient(app)
    try:
        for workspace in (left, right):
            assert client.post("/api/v1/workspaces", json={"workspace_id": workspace}).status_code == 201
        response = client.post(f"/api/v1/workspaces/{left}/knowledge",
                               json={"type": "text", "title": "Ví dụ", "content": "Tài liệu giả lập"})
        assert response.status_code == 201
        assert response.json()["status"] == "ready"
        assert rag_service.knowledge_retrieve(left, "Tài liệu")
        assert not rag_service.knowledge_retrieve(right, "Tài liệu")
    finally:
        postgres.execute("DELETE FROM workspaces WHERE workspace_id IN (%s,%s)", (left, right))
