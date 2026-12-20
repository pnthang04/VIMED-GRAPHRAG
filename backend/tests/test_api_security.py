from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.routers import workspaces


def test_health_is_public(monkeypatch):
    monkeypatch.setattr(settings, "API_KEY", "test-only")
    assert TestClient(app).get("/health").status_code == 200


def test_api_key_guards_every_api_route(monkeypatch):
    monkeypatch.setattr(settings, "API_KEY", "test-only")
    monkeypatch.setattr(workspaces, "fetch_all", lambda *args: [])
    client = TestClient(app)
    for path in ("/api/v1/workspaces", "/api/v1/unknown"):
        response = client.get(path)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthorized"
    assert client.get("/api/v1/workspaces", headers={"X-API-Key": "test-only"}).status_code == 200


def test_cors_default_denies_origin():
    response = TestClient(app).options("/api/v1/workspaces", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "GET",
    })
    assert "access-control-allow-origin" not in response.headers


def test_legacy_admin_routes_are_absent(monkeypatch):
    monkeypatch.setattr(settings, "API_KEY", "")
    client = TestClient(app)
    assert client.get("/api/v1/accounts").status_code == 404
    assert client.post("/api/v1/run").status_code == 404


def test_configured_cors(monkeypatch):
    import importlib
    import app.main as main
    monkeypatch.setattr(settings, "CORS_ORIGINS", "https://clinic.example")
    configured_app = importlib.reload(main).app
    try:
        response = TestClient(configured_app).options("/api/v1/workspaces", headers={
            "Origin": "https://clinic.example",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-api-key",
        })
        assert response.headers["access-control-allow-origin"] == "https://clinic.example"
    finally:
        monkeypatch.setattr(settings, "CORS_ORIGINS", "")
        importlib.reload(main)
