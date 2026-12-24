"""Run against the disposable compose stack using only the standard library."""
import json
import os
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from uuid import uuid4

from fake_openai import ANSWER, MARKER


def request(path, body=None, authenticated=True, content_type="application/json"):
    headers = {"Content-Type": content_type}
    if authenticated:
        headers["X-API-Key"] = os.environ["API_KEY"]
    data = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None
    req = Request("http://127.0.0.1:8508" + path, data=data, headers=headers)
    with urlopen(req, timeout=90) as response:
        return response.read().decode()


def wait_for_frontend():
    for _ in range(60):
        try:
            with urlopen("http://127.0.0.1:8510/", timeout=5) as response:
                assert response.status == 200
                return
        except OSError:
            time.sleep(2)
    raise RuntimeError("Frontend unavailable")


def login(password):
    request = Request("http://127.0.0.1:8510/login", data=f"username=admin&password={password}".encode())
    try:
        with urlopen(request, timeout=10) as response:
            return response.status
    except HTTPError as error:
        return error.code


def main():
    try:
        request("/api/v1/workspaces", authenticated=False)
    except HTTPError as error:
        assert error.code == 401
    else:
        raise AssertionError("API key guard missing")
    workspace = f"smoke_{uuid4().hex}"
    request("/api/v1/workspaces", {"workspace_id": workspace})
    boundary = "vimed-smoke-boundary"
    multipart = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"type\"\r\n\r\ndocument\r\n"
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"title\"\r\n\r\nSmoke document\r\n"
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"example.txt\"\r\n"
        f"Content-Type: text/plain\r\n\r\n{MARKER}: Synthetic health document.\r\n--{boundary}--\r\n"
    ).encode()
    path = f"/api/v1/workspaces/{workspace}/knowledge"
    document = json.loads(request(path, multipart, content_type=f"multipart/form-data; boundary={boundary}"))
    for _ in range(30):
        items = json.loads(request(path))["items"]
        status = next(item["status"] for item in items if item["id"] == document["id"])
        if status != "processing":
            break
        time.sleep(1)
    assert status == "ready", status
    query = {"workspace_id": workspace, "message": "Tài liệu nói gì?", "route": "knowledge"}
    assert json.loads(request("/api/v1/chat", query))["answer"] == ANSWER
    stream = request("/api/v1/chat/stream", query)
    assert "event: token" in stream and "event: done" in stream and "event: error" not in stream
    tokens = [json.loads(line[6:])["token"] for line in stream.splitlines() if line.startswith('data: {"token":')]
    assert "".join(tokens) == ANSWER
    wait_for_frontend()
    assert login("wrong") == 401
    assert login("smoke-only") == 200
    print("Compose smoke passed")


if __name__ == "__main__":
    main()
