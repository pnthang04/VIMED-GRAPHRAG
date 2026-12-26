import io

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


def upload(filename, data):
    return TestClient(app).post(
        "/api/v1/workspaces/w1/knowledge",
        files={"file": (filename, io.BytesIO(data), "application/octet-stream")},
        data={"title": "test", "type": "document"},
    )


def test_oversized_upload_rejected_before_processing(monkeypatch):
    monkeypatch.setattr(settings, "API_KEY", "")
    monkeypatch.setattr(settings, "DAILY_BUDGET_USD", 0)
    monkeypatch.setattr(settings, "MAX_UPLOAD_BYTES", 8)
    assert upload("record.pdf", b"x" * 9).status_code == 413


def test_unsupported_upload_extension_rejected(monkeypatch):
    monkeypatch.setattr(settings, "API_KEY", "")
    monkeypatch.setattr(settings, "DAILY_BUDGET_USD", 0)
    assert upload("payload.exe", b"MZ").status_code == 415
    assert upload("payload.pdf", b"MZ").status_code == 415
