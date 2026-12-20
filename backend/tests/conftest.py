import pytest
import requests


@pytest.fixture(autouse=True)
def prohibit_external_http(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("Tests must mock external HTTP requests")
    monkeypatch.setattr(requests.sessions.Session, "request", blocked)
